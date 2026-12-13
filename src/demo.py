"""Collect one post from one example account in a fresh directory."""

import argparse
import json
import os
import sys
from uuid import uuid4

from instaloader import Profile
from instaloader.exceptions import AbortDownloadException, InstaloaderException

from scraper import FIELD_SEPARATOR, ROOT, load_session, handle, make_loader


def run(target, login=None, public=False):
    name = handle(target)
    output = ROOT / "data/demo" / uuid4().hex
    folder = output / name
    with make_loader(output, full=True) as loader:
        if public:
            loader.download_comments = False
        else:
            load_session(loader, login)
        profile = Profile.from_username(loader.context, name)
        post = next(iter(profile.get_posts()), None)
        if post is None:
            raise ValueError(f"No accessible posts for @{name}.")
        output.mkdir(parents=True, mode=0o700)
        loader.save_profile_id(profile)
        loader.download_post(post, target=name)
        if loader.has_stored_errors:
            raise ValueError(f"Incomplete download in {folder}.")
        metadata = folder / f"{post.shortcode}.txt"
        code, date, author, rest = metadata.read_text(encoding="utf-8").split(FIELD_SEPARATOR, 3)
        caption, likes, comments = rest.rstrip("\n").rsplit(FIELD_SEPARATOR, 2)
        if (code != post.shortcode or not author or not date
                or (folder / "id").read_text().strip() != str(profile.userid)):
            raise ValueError(f"Post verification failed in {folder}.")
        if not public:
            path = folder / f"{code}_comments.json"
            threads = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            if not threads and post.comments:
                raise ValueError(f"Saved metadata in {folder}, but Instagram returned no "
                                 f"comment threads for a post reporting {comments} comments.")
            replies = sum(len(thread.get("answers", [])) for thread in threads)
            print(f"Saved {len(threads)} comment threads and {replies} replies.")
        mode = "public" if public else "load_sessiond"
        print(f"Verified {mode} post {code} by @{author} ({date} UTC), "
              f"{len(caption)} caption characters, likes={likes}, comments={comments}.")
        print(folder)
        return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?", default="nyctourism")
    auth = parser.add_mutually_exclusive_group()
    auth.add_argument("--login", default=os.getenv("IG_USERNAME"))
    auth.add_argument("--public", action="store_true", help="Skip login and comment threads")
    args = parser.parse_args()
    try:
        run(args.target, args.login, args.public)
    except (InstaloaderException, AbortDownloadException, OSError, EOFError, ValueError) as exc:
        sys.exit(f"Demo failed: {exc}")
