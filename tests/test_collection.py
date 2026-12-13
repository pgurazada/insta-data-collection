import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import instagram
import scraper

OWN = {"id": "123", "username": "nyctourism"}
POST = {
    "id": "456", "permalink": "https://www.instagram.com/p/C0Rx4ops_aT/",
    "timestamp": "2023-11-30T18:02:06+0100", "media_type": "VIDEO",
    "like_count": 686, "comments_count": 4,
}
NEXT = {"next": "https://example.invalid/?access_token=ignored", "cursors": {"after": "abc"}}


def response(payload):
    return io.BytesIO(json.dumps(payload).encode())


def image():
    stream = io.BytesIO(b"image")
    stream.headers = Message()
    stream.headers["Content-Type"] = "image/jpeg"
    return stream


class CollectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ids = self.root / "handles.csv"
        self.ids.write_text(" @NYCTourism \n\nnyctourism\n")
        self.folder = self.root / "nyctourism"
        self.stderr = io.StringIO()

    def collect(self, *responses, full=True, status=0):
        args = ["scraper", "--ids", str(self.ids), "--output", str(self.root)]
        with (patch("instagram.urlopen", side_effect=responses) as http,
              patch.dict(os.environ, IG_USER_ID="123", IG_ACCESS_TOKEN="secret"),
              patch.object(sys, "argv", args),
              redirect_stdout(io.StringIO()), redirect_stderr(self.stderr)):
            self.assertEqual(scraper.main(full), status, self.stderr.getvalue())
        self.assertNotIn("secret", self.stderr.getvalue())
        return [call.args[0] for call in http.call_args_list]

    def test_legacy_metadata_and_paginated_comments(self):
        fixture = ROOT / "testdata/nyctourism/C0Rx4ops_aT.txt"
        caption = fixture.read_text(encoding="utf-8").split("xxFLDxx")[3]
        comment = {"id": "7", "text": "hello", "timestamp": POST["timestamp"],
                   "from": {"id": "42", "username": "reader"}, "like_count": 0}
        requests = self.collect(
            response(OWN), response({"data": [dict(POST, caption=caption)], "paging": NEXT}),
            response({"data": [dict(comment, replies={"data": [], "paging": NEXT})],
                      "paging": NEXT}),
            response({"data": [dict(comment, id="8")]}),
            response({"data": [dict(comment, id="9")]}),
            response({"data": []}),
        )
        self.assertEqual((self.folder / fixture.name).read_bytes(), fixture.read_bytes())
        comments = json.loads((self.folder / "C0Rx4ops_aT_comments.json").read_text())
        self.assertEqual([c["id"] for c in comments], [7, 9])
        self.assertEqual(comments[0]["answers"][0]["id"], 8)
        self.assertEqual(comments[0]["created_at"], 1701363726)
        self.assertEqual(comments[0]["owner"]["username"], "reader")
        for req in requests:
            self.assertEqual(req.get_header("Authorization"), "Bearer secret")
            self.assertEqual(req.host, "graph.facebook.com")
            self.assertNotIn("secret", req.full_url)
        for req, path in zip(requests[3:], ["7/replies", "456/comments", "123/media"], strict=True):
            self.assertTrue(urlsplit(req.full_url).path.endswith(path))
            self.assertEqual(parse_qs(urlsplit(req.full_url).query)["after"], ["abc"])

    def test_discovery_carousel_hidden_counts_and_nested_cursor(self):
        self.ids.write_text("visit.chicago")
        target = {"username": "visit.chicago", "id": "100"}
        children = [{"media_type": "VIDEO"},
                    {"media_type": "IMAGE", "media_url": "https://cdn.example/image"}]
        post = dict(POST, media_type="CAROUSEL_ALBUM", children={"data": children})
        del post["like_count"]
        page = {"data": [post], "paging": {"cursors": {"after": "more"}}}
        requests = self.collect(
            response(OWN), response({"business_discovery": dict(target, media=page)}),
            image(), response({"business_discovery": dict(target, media={"data": []})}))
        folder = self.root / target["username"]
        self.assertEqual(requests[2], children[1]["media_url"])
        self.assertEqual((folder / "C0Rx4ops_aT_2.jpg").read_bytes(), b"image")
        self.assertFalse(list(folder.glob("*.json")))
        self.assertTrue((folder / "C0Rx4ops_aT.txt").read_text().endswith("xxFLDxxxxFLDxx4\n"))
        query = parse_qs(urlsplit(requests[3].full_url).query)["fields"][0]
        self.assertIn("business_discovery.username(visit.chicago)", query)
        self.assertIn("media.after(more)", query)
        self.assertIn("unavailable", self.stderr.getvalue())

    def test_metadata_only(self):
        requests = self.collect(response(OWN), response({"data": [POST]}), full=False)
        self.assertEqual(len(requests), 2)
        self.assertEqual((self.folder / "C0Rx4ops_aT.txt").read_text(),
                         "C0Rx4ops_aTxxFLDxx2023-11-30_17-02-06xxFLDxxnyctourismxxFLDxx\n")

    def test_invalid_handles_rejected_before_request(self):
        for value in ["../outside", "foo,bar", "  ", "a){media}"]:
            self.ids.write_text(value)
            self.collect(status=1)

    def test_rate_limit_and_expired_token_stop_batch(self):
        self.ids.write_text("nyctourism\nother")
        for status, code in [(400, 190), (429, 4)]:
            error = HTTPError("url", status, "error", {},
                              response({"error": {"code": code, "message": "secret"}}))
            self.collect(response(OWN), error, status=1)
            self.assertIn(f"code {code}", self.stderr.getvalue())

    def test_ineligible_profile_does_not_skip_remaining_handles(self):
        self.ids.write_text("other\nnyctourism")
        self.collect(response(OWN), response({"business_discovery": None}),
                     response({"data": []}), status=1)
        self.assertTrue((self.folder / "id").exists())

    def test_partial_image_is_removed(self):
        partial = image()
        partial.headers["Content-Length"] = "500"
        with patch("instagram.urlopen", return_value=partial):
            with self.assertRaises(instagram.CollectionError):
                instagram.download("https://cdn.example/photo", self.root / "photo.jpg")
        self.assertEqual(list(self.root.iterdir()), [self.ids])

    def test_comment_failure_keeps_image_and_existing_comments(self):
        self.folder.mkdir()
        old = self.folder / "C0Rx4ops_aT_comments.json"
        old.write_text('[{"id": 42}]')
        post = dict(POST, media_type="IMAGE", media_url="https://cdn.example/photo")
        self.collect(response(OWN), response({"data": [post]}), image(),
                     response({"error": {"code": 10}}), status=1)
        self.assertEqual(old.read_text(), '[{"id": 42}]')
        self.assertEqual((self.folder / "C0Rx4ops_aT.jpg").read_bytes(), b"image")

    def test_missing_image_still_collects_comments(self):
        post = dict(POST, media_type="IMAGE")
        self.collect(response(OWN), response({"data": [post]}),
                     response({"data": []}), status=1)
        self.assertEqual((self.folder / "C0Rx4ops_aT_comments.json").read_text(), "[]")

    def test_repeated_cursor_fails_without_looping(self):
        self.collect(response(OWN), response({"data": [], "paging": NEXT}),
                     response({"data": [], "paging": NEXT}), status=1)
        self.assertIn("cursor", self.stderr.getvalue())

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

    def test_liker_script_preserves_pickle(self):
        old = self.root / "nyctourism-likes.p"
        old.write_bytes(b"original")
        result = subprocess.run([sys.executable, ROOT / "src/insta-like-scraper.py"],
                                cwd=self.root, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("individual liker IDs", result.stderr)
        self.assertEqual(old.read_bytes(), b"original")
