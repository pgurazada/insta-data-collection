"""Create or refresh an Instaloader session in an interactive terminal."""

import argparse
import os
import re
import sys
import webbrowser
from urllib.parse import urljoin, urlsplit

from instaloader import Instaloader
from instaloader.exceptions import (
    AbortDownloadException, InstaloaderException, LoginException, LoginRequiredException,
)

from scraper import handle


def open_checkpoint(message):
    # Instaloader 4.16.1 embeds a sometimes relative URL in LoginException.
    match = re.search(r"Point your browser to (\S+) - follow the instructions", message)
    if not match:
        return False
    try:
        url = urljoin("https://www.instagram.com/", match[1])
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc not in {"www.instagram.com", "instagram.com"}:
            return False
        return webbrowser.open(url)
    except (ValueError, OSError, webbrowser.Error):
        return False


def create_session(loader, username):
    if not sys.stdin.isatty():
        raise LoginRequiredException("Session setup requires an interactive terminal.")
    username = handle(username or input("Instagram login username: "))
    try:
        loader.interactive_login(username)
    except LoginException as exc:
        if "checkpoint" not in str(exc).lower():
            raise
        opened = open_checkpoint(str(exc))
        guidance = (
            "If the browser shows only your feed, the check is still unresolved."
            if opened else "The verification link could not be opened."
        )
        raise LoginRequiredException(
            f"Instagram requested verification for Instaloader. {guidance} "
            "Check the Instagram app on your phone for a matching login request. "
            "Do not retry the password unless you have completed verification."
        ) from None
    if loader.test_login() != username:
        raise LoginRequiredException("Instagram did not confirm the new login.")
    loader.save_session_to_file()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--login", default=os.getenv("IG_USERNAME"))
    args = parser.parse_args()
    try:
        with Instaloader(request_timeout=30, max_connection_attempts=1) as loader:
            create_session(loader, args.login)
    except (InstaloaderException, AbortDownloadException, OSError, EOFError, ValueError) as exc:
        sys.exit(f"Session setup failed: {exc}")
