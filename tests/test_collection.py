import io
import json
import os
import pickle
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from instaloader.exceptions import ConnectionException, LoginException, LoginRequiredException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import demo
import login
import scraper


class CollectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ids = self.root / "handles.csv"
        self.ids.write_text(" @NYCTourism \n\nnyctourism\n")
        self.folder = self.root / "nyctourism"
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_input(self):
        self.assertEqual(scraper.usernames(self.ids), ["nyctourism"])
        for text in ("", "../outside", "foo,bar", ",bar"):
            self.ids.write_text(text)
            with self.assertRaises(ValueError):
                scraper.usernames(self.ids)

    def test_session_is_verified(self):
        loader = Mock()
        loader.test_login.return_value = "reader"
        scraper.load_session(loader, "@Reader")
        loader.load_session_from_file.assert_called_once_with("reader")
        loader.interactive_login.assert_not_called()

    def test_invalid_session_stops_worker(self):
        loader = Mock()
        loader.has_stored_errors = False
        with patch("sys.stdin.isatty", return_value=False):
            for user in (None, "different"):
                loader.test_login.return_value = user
                with self.assertRaises(LoginRequiredException):
                    scraper.load_session(loader, "reader")
        loader.interactive_login.assert_not_called()

    def test_missing_or_broken_session_never_starts_login(self):
        for error in (FileNotFoundError(), EOFError(), pickle.UnpicklingError()):
            loader = Mock()
            loader.load_session_from_file.side_effect = error
            with (self.subTest(error=type(error)), patch("sys.stdin.isatty", return_value=True),
                  self.assertRaisesRegex(LoginRequiredException, "src/login.py --login reader")):
                scraper.load_session(loader, "reader")
            loader.test_login.assert_not_called()
            loader.interactive_login.assert_not_called()
            loader.save_session_to_file.assert_not_called()

    def test_demo_rejects_expired_session_before_writing_output(self):
        with (patch.object(demo, "ROOT", self.root),
              patch("instaloader.Instaloader.load_session_from_file"),
              patch("instaloader.Instaloader.test_login", return_value=None),
              patch("instaloader.Instaloader.interactive_login") as prompt,
              patch("demo.Profile.from_username") as lookup,
              self.assertRaisesRegex(LoginRequiredException, "no longer logged in")):
            demo.run("nyctourism", "reader")
        lookup.assert_not_called()
        prompt.assert_not_called()
        self.assertFalse((self.root / "data/demo").exists())

    def test_setup_requires_terminal(self):
        loader = Mock()
        with (patch("sys.stdin.isatty", return_value=False),
              self.assertRaisesRegex(LoginRequiredException, "interactive terminal")):
            login.create_session(loader, "reader")
        loader.interactive_login.assert_not_called()
        loader.save_session_to_file.assert_not_called()

    def test_failed_session_check_does_not_prompt_for_password(self):
        loader = Mock()
        loader.test_login.return_value = None
        loader.has_stored_errors = True
        with (patch("sys.stdin.isatty", return_value=True),
              self.assertRaisesRegex(LoginRequiredException, "status is unknown")):
            scraper.load_session(loader, "reader")
        loader.interactive_login.assert_not_called()
        loader.save_session_to_file.assert_not_called()

    def test_fresh_login_verified_before_saving(self):
        loader = Mock()
        loader.test_login.side_effect = [None, "reader"]
        with patch("sys.stdin.isatty", return_value=True):
            with self.assertRaises(LoginRequiredException):
                login.create_session(loader, "reader")
            loader.save_session_to_file.assert_not_called()
            login.create_session(loader, "reader")
        loader.save_session_to_file.assert_called_once_with()

    def test_relative_checkpoint_opens_on_instagram_without_logging_link(self):
        loader = Mock()
        loader.interactive_login.side_effect = LoginException(
            "Login: Checkpoint required. Point your browser to /auth_platform/?apc=private "
            "- follow the instructions, then retry.")
        with (patch("sys.stdin.isatty", return_value=True),
              patch("login.webbrowser.open", return_value=True) as browser,
              self.assertRaises(LoginRequiredException) as error):
            login.create_session(loader, "reader")
        browser.assert_called_once_with("https://www.instagram.com/auth_platform/?apc=private")
        self.assertNotIn("private", str(error.exception))
        self.assertIn("only your feed", str(error.exception))
        self.assertIn("Do not retry", str(error.exception))
        loader.interactive_login.assert_called_once_with("reader")
        loader.save_session_to_file.assert_not_called()

    def test_checkpoint_never_opens_untrusted_links(self):
        with patch("login.webbrowser.open") as browser:
            for url in ("//evil.example/", "https://instagram.com@evil.example/",
                        "http://www.instagram.com/", "https://instagram.com.example/"):
                self.assertFalse(login.open_checkpoint(
                    f"Point your browser to {url} - follow the instructions, then retry."))
            browser.assert_not_called()

    def test_current_download_api(self):
        loader = Mock()
        with patch("scraper.Profile.from_username") as lookup:
            scraper.collect_profile(loader, "nyctourism")
        lookup.assert_called_once_with(loader.context, "nyctourism")
        loader.save_profile_id.assert_called_once_with(lookup.return_value)
        loader.download_profiles.assert_called_once_with(
            {lookup.return_value}, raise_errors=True)

    def fixture_post(self):
        fixture = ROOT / "testdata/nyctourism/C0Rx4ops_aT.txt"
        fields = fixture.read_text(encoding="utf-8").split("xxFLDxx")
        return SimpleNamespace(
            shortcode=fields[0], date_utc=datetime(2023, 11, 30, 17, 2, 6),
            date_local=datetime(2023, 11, 30), profile=fields[2], caption=fields[3],
            likes=686, comments=4, typename="GraphVideo", is_video=True)

    def test_instaloader_writes_legacy_metadata(self):
        post = self.fixture_post()
        original = (ROOT / "testdata/nyctourism/C0Rx4ops_aT.txt").read_bytes()
        for full in (True, False):
            with scraper.make_loader(self.root, full) as loader:
                self.assertEqual(loader.download_pictures, full)
                self.assertFalse(loader.download_videos)
                self.assertFalse(loader.download_video_thumbnails)
                self.assertFalse(loader.save_metadata)
                with patch.object(loader, "update_comments") as comments:
                    loader.download_post(post, target="nyctourism")
                    self.assertEqual(comments.call_count, int(full))
                expected = original if full else original.rsplit(b"xxFLDxx", 2)[0] + b"\n"
                self.assertEqual((self.folder / "C0Rx4ops_aT.txt").read_bytes(), expected)

    def test_demo_downloads_only_one_post(self):
        profile = Mock(username="nyctourism", userid=18078794)
        post = self.fixture_post()
        owner = Mock()
        owner._asdict.return_value = {"username": "example"}
        reply = SimpleNamespace(id=2, text="reply", owner=owner, likes_count=0,
                                created_at_utc=post.date_utc)
        thread = SimpleNamespace(id=1, text="comment", owner=owner, likes_count=1,
                                 created_at_utc=post.date_utc, answers=[reply])
        post.get_comments = Mock(return_value=iter([thread]))
        profile.get_posts.return_value = iter([post, self.fixture_post()])
        with (patch.object(demo, "ROOT", self.root),
              patch("demo.Profile.from_username", return_value=profile),
              patch("demo.load_session") as login):
            folder = demo.run("nyctourism", "reader")
            login.assert_called_once()
            post.get_comments.assert_called_once()
        comments = json.loads((folder / f"{post.shortcode}_comments.json").read_text())
        self.assertEqual(comments[0]["answers"][0]["text"], "reply")
        self.assertEqual((folder / "id").read_text().strip(), "18078794")
        self.assertEqual(len(list(folder.glob("*.txt"))), 1)

    def test_positive_count_without_threads_is_partial(self):
        profile = Mock(username="nyctourism", userid=18078794)
        post = self.fixture_post()
        post.get_comments = Mock(return_value=iter([]))
        profile.get_posts.return_value = iter([post])
        with (patch.object(demo, "ROOT", self.root),
              patch("demo.Profile.from_username", return_value=profile),
              patch("demo.load_session"),
              self.assertRaisesRegex(ValueError, "no comment threads")):
            demo.run("nyctourism", "reader")

    def test_public_demo_skips_comments_and_login(self):
        profile = Mock(username="nyctourism", userid=18078794)
        profile.get_posts.return_value = iter([self.fixture_post()])
        with (patch.object(demo, "ROOT", self.root),
              patch("demo.Profile.from_username", return_value=profile),
              patch("demo.load_session") as login,
              patch("instaloader.Instaloader.update_comments") as comments):
            demo.run("nyctourism", public=True)
            login.assert_not_called()
            comments.assert_not_called()

    def test_liker_ids_and_backup_captions(self):
        self.folder.mkdir()
        (self.folder / "Ab_cd.txt").touch()
        (self.folder / "Ab_cd_old_01.txt").touch()
        loader = Mock()
        with patch("scraper.Post.from_shortcode") as lookup:
            lookup.return_value.get_likes.return_value = [Mock(userid=123)]
            scraper.collect_likes(loader, self.folder)
        lookup.assert_called_once_with(loader.context, "Ab_cd")
        self.assertEqual(pickle.loads((self.root / "nyctourism-likes.p").read_bytes()),
                         {"Ab_cd": [123]})

    def test_failed_likes_leave_previous_results(self):
        old = self.root / "nyctourism-likes.p"
        old.write_bytes(b"previous")
        with self.assertRaises(ValueError):
            scraper.collect_likes(Mock(), self.folder)
        self.folder.mkdir()
        (self.folder / "abc.txt").touch()
        with patch("scraper.Post.from_shortcode", side_effect=ConnectionException()):
            with self.assertRaises(ConnectionException):
                scraper.collect_likes(Mock(), self.folder)
        self.assertEqual(old.read_bytes(), b"previous")

    def test_worker_shutdown_only_after_success_and_explicit_configuration(self):
        fake = self.root / "gcloud"
        fake.write_text('#!/bin/bash\necho "$@"\n')
        fake.chmod(0o700)
        env = {"PATH": f"{self.root}:/usr/bin:/bin", "PYTHON": sys.executable}
        runner = ["bash", ROOT / "scripts/runscraper.sh"]
        result = subprocess.run([*runner, "--help"], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("instances stop", result.stdout)
        env.update(WORKER_INSTANCE="test-worker", WORKER_ZONE="test-zone")
        result = subprocess.run([*runner, "--ids", self.ids], env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("instances stop", result.stdout)
        result = subprocess.run([*runner, "--help"], env=env, capture_output=True, text=True)
        self.assertNotIn("instances stop", result.stdout)
        env["PYTHON"] = "/usr/bin/true"
        result = subprocess.run(runner, env=env, capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), "compute instances stop test-worker --zone=test-zone")
