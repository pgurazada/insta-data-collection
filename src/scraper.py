"""Collect Instagram post metadata with Instaloader."""

import argparse
import csv
import os
import pickle
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from instaloader import Instaloader, Post, Profile
from instaloader.exceptions import (
    AbortDownloadException, InstaloaderException, LoginRequiredException,
    TooManyRequestsException,
)

ROOT = Path(__file__).resolve().parents[1]
FIELD_SEPARATOR = "xxFLDxx"
META_DATA = FIELD_SEPARATOR.join(("{shortcode}", "{date_utc}", "{profile}", "{caption}"))
META_DATA_PATTERN = FIELD_SEPARATOR.join((META_DATA, "{likes}", "{comments}"))


def handle(value):
    name = value.strip().removeprefix("@").lower()
    if not re.fullmatch(r"[a-z0-9_][a-z0-9_.]{0,29}", name):
        raise ValueError("Invalid Instagram handle.")
    return name


def usernames(path):
    names = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        for number, row in enumerate(csv.reader(source), 1):
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            if len(row) != 1:
                raise ValueError(f"Expected one Instagram handle on row {number}.")
            names[handle(row[0])] = None
    if not names:
        raise ValueError("No Instagram handles supplied.")
    return list(names)


def make_loader(output, full):
    return Instaloader(
        dirname_pattern=str(output / "{target}"),
        filename_pattern="{shortcode}",
        download_pictures=full,
        download_videos=False,
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=full,
        save_metadata=False,
        compress_json=False,
        post_metadata_txt_pattern=META_DATA_PATTERN if full else META_DATA,
        request_timeout=30,
        max_connection_attempts=2,
    )


def load_session(loader, username):
    """Collectors only read a session created in advance by the user."""
    if not username:
        raise ValueError("Supply --login USERNAME or set IG_USERNAME.")
    username = handle(username)
    setup = f".venv/bin/python src/login.py --login {username}"
    try:
        loader.load_session_from_file(username)
    except FileNotFoundError:
        raise LoginRequiredException(f"No saved session. Run {setup} in a terminal.") from None
    except (EOFError, pickle.UnpicklingError):
        raise LoginRequiredException(f"Unreadable session. Recreate it with {setup}.") from None
    verified = loader.test_login()
    if verified == username:
        return
    if verified:
        raise LoginRequiredException("Saved session belongs to a different Instagram account.")
    if loader.has_stored_errors:
        raise LoginRequiredException(
            "Instaloader could not check the saved session. Its status is unknown. "
            "Resolve any pending Instagram verification before trying again."
        )
    raise LoginRequiredException(f"Saved session is no longer logged in. Run {setup}.")


def collect_profile(loader, name):
    profile = Profile.from_username(loader.context, name)
    loader.save_profile_id(profile)
    loader.download_profiles({profile}, raise_errors=True)


def collect_likes(loader, folder):
    likes = {}
    for path in sorted(folder.glob("*.txt")):
        # Instaloader retains edited captions as shortcode_old_01.txt, etc.
        if re.search(r"_old_\d+$", path.stem) or not re.fullmatch(r"[\w-]+", path.stem):
            continue
        post = Post.from_shortcode(loader.context, path.stem)
        likes[path.stem] = [profile.userid for profile in post.get_likes()]
    if not likes:
        raise ValueError(f"No post metadata found in {folder}. Run the post collector first.")
    output = folder.with_name(folder.name + "-likes.p")
    stream = NamedTemporaryFile(dir=output.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            pickle.dump(likes, stream, protocol=pickle.HIGHEST_PROTOCOL)
        temp.replace(output)
    finally:
        temp.unlink(missing_ok=True)


def main(full=False, likes=False):
    parser = argparse.ArgumentParser(description="Collect Instagram data using Instaloader.")
    default = "raw/ids.txt" if full or likes else "processed/insta-ids.csv"
    parser.add_argument("--ids", type=Path, default=ROOT / "data" / default)
    parser.add_argument("--output", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--login", default=os.getenv("IG_USERNAME"),
                        help="Owner of the saved Instaloader session (default IG_USERNAME)")
    args = parser.parse_args()
    failed = False
    try:
        names = usernames(args.ids)
        with make_loader(args.output, full) as loader:
            load_session(loader, args.login)
            for name in names:
                print(f"Collecting @{name}", flush=True)
                try:
                    if likes:
                        collect_likes(loader, args.output / name)
                    else:
                        collect_profile(loader, name)
                except (TooManyRequestsException, LoginRequiredException):
                    raise
                except (InstaloaderException, ValueError) as exc:
                    print(f"{name}: {exc}", file=sys.stderr)
                    failed = True
            failed |= loader.has_stored_errors
    except (InstaloaderException, AbortDownloadException, OSError, csv.Error,
            ValueError, EOFError, pickle.UnpicklingError) as exc:
        print(f"Collection failed: {exc}", file=sys.stderr)
        return 1
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
