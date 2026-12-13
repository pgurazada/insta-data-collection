"""Collect available liker IDs for posts already saved by Instaloader."""

from scraper import main

if __name__ == "__main__":
    raise SystemExit(main(likes=True))
