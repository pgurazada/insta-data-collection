"""Collect post metadata, optionally with images and managed-account comments."""

import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from instagram import CollectionError, Instagram, PROFILE_FIELDS, StopCollection, download

ROOT = Path(__file__).resolve().parents[1]
FIELD_SEPARATOR = "xxFLDxx"
MEDIA = "id,permalink,timestamp,caption"
IMAGE = "media_type,media_url"
FULL_MEDIA = f"{MEDIA},like_count,comments_count,{IMAGE},children{{{IMAGE}}}"


def usernames(path):
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        for number, row in enumerate(csv.reader(source), 1):
            if not row or not row[0].strip():
                continue
            name = row[0].strip().removeprefix("@").lower()
            if len(row) != 1 or not re.fullmatch(r"[a-z0-9_][a-z0-9_.]{0,29}", name):
                raise CollectionError(f"Invalid Instagram handle on row {number}.")
            if name not in seen:
                seen.add(name)
                yield name
    if not seen:
        raise CollectionError("No Instagram handles supplied.")


def utc(timestamp):
    return datetime.fromisoformat(timestamp).astimezone(timezone.utc)


def format_comment(item, replies=()):
    return {
        "id": int(item["id"]),
        "created_at": int(utc(item["timestamp"]).timestamp()),
        "text": item["text"],
        "owner": item.get("from") or {},
        "likes_count": item.get("like_count"),
        "answers": [format_comment(reply) for reply in replies],
    }


def save_images(api, folder, post, code):
    if post["media_type"] == "IMAGE":
        download(post.get("media_url"), folder / f"{code}.jpg")
    elif post["media_type"] == "CAROUSEL_ALBUM":
        children = api.edge(f"{post['id']}/children", IMAGE, post["children"])
        for index, child in enumerate(children, 1):
            if child["media_type"] == "IMAGE":
                download(child.get("media_url"), folder / f"{code}_{index}.jpg")


def save_post(api, folder, post, full, managed):
    match = re.fullmatch(r"/(?:[^/]+/)?(?:p|reels?|tv)/([A-Za-z0-9_-]+)/?",
                         urlsplit(post["permalink"]).path)
    if not match:
        raise CollectionError("Unrecognized Instagram permalink.")
    code = match[1]
    date = utc(post["timestamp"]).strftime("%Y-%m-%d_%H-%M-%S")
    fields = [code, date, folder.name, post.get("caption") or ""]
    if full:
        fields.extend(str(post[key]) if post.get(key) is not None else ""
                      for key in ("like_count", "comments_count"))
    metadata = folder / f"{code}.txt"
    metadata.write_text(FIELD_SEPARATOR.join(fields) + "\n", encoding="utf-8")
    if not full:
        return False
    try:
        save_images(api, folder, post, code)
    except StopCollection:
        raise
    except CollectionError as exc:
        print(f"{folder.name} post {code}: {exc}", file=sys.stderr)
        failed = True
    else:
        failed = False
    if managed:
        comments = [format_comment(item, replies) for item, replies in api.comments(post["id"])]
        (folder / f"{code}_comments.json").write_text(
            json.dumps(comments, indent=4), encoding="utf-8")
    return failed


def collect(api, own, name, folder, full):
    managed = name == own["username"].lower()
    fields = FULL_MEDIA if full else MEDIA
    if managed:
        profile = own
        posts = api.edge(f"{api.account_id}/media", fields)
    else:
        profile = api.discover(name, fields)
        posts = api.discovery_posts(profile, fields)
        if full:
            print(f"{name} uses Business Discovery. Comment text is unavailable.", file=sys.stderr)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "id").write_text(str(profile["id"]) + "\n", encoding="utf-8")
    failed = False
    if full and profile.get("profile_picture_url"):
        try:
            download(profile["profile_picture_url"], folder / "profile_pic.jpg")
        except CollectionError as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            failed = True
    for post in posts:
        try:
            failed |= save_post(api, folder, post, full, managed)
        except StopCollection:
            raise
        except CollectionError as exc:
            print(f"{name} post {post.get('id')}: {exc}", file=sys.stderr)
            failed = True
    return failed


def main(full=False):
    parser = argparse.ArgumentParser(description=__doc__)
    default = "raw/ids.txt" if full else "processed/insta-ids.csv"
    parser.add_argument("--ids", type=Path, default=ROOT / "data" / default)
    parser.add_argument("--output", type=Path, default=ROOT / "data/raw")
    args = parser.parse_args()
    failed = False
    try:
        names = list(usernames(args.ids))
        api = Instagram(os.getenv("IG_USER_ID", ""), os.getenv("IG_ACCESS_TOKEN", ""))
        own = api.get(api.account_id, fields=PROFILE_FIELDS)
        for name in names:
            print(f"Collecting @{name}", flush=True)
            try:
                failed |= collect(api, own, name, args.output / name, full)
            except StopCollection:
                raise
            except CollectionError as exc:
                print(f"{name}: {exc}", file=sys.stderr)
                failed = True
    except (CollectionError, OSError, csv.Error, ValueError, KeyError, TypeError) as exc:
        print(f"Collection failed: {exc}", file=sys.stderr)
        return 1
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
