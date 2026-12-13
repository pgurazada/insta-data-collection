"""Instagram Graph API with Facebook Login."""

import json
import re
from http.client import HTTPException
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

GRAPH = "https://graph.facebook.com/v26.0"
COMMENT_FIELDS = "id,timestamp,text,from,like_count"
PROFILE_FIELDS = "id,username,profile_picture_url"


class CollectionError(Exception):
    pass


class StopCollection(CollectionError):
    """Authentication and quota failures affect the entire run."""


def check_error(payload, status=200):
    if not isinstance(payload, dict):
        payload = {"error": {}}
    if "error" not in payload and status == 200:
        return
    error = payload.get("error") or {}
    code = error.get("code")
    detail = f"Graph API HTTP {status}, code {code}, subcode {error.get('error_subcode')}"
    if status == 429 or code in (4, 17, 32, 613, 80002):
        raise StopCollection(f"{detail}. Rate limited. Retry later.")
    if status == 401 or code in (102, 190):
        raise StopCollection(f"{detail}. Check the access token.")
    raise CollectionError(f"{detail}. Check account eligibility and app permissions.")


class Instagram:
    def __init__(self, account_id, token):
        if not re.fullmatch(r"[0-9]+", account_id) or not token.strip():
            raise StopCollection("Set IG_USER_ID (numeric) and IG_ACCESS_TOKEN.")
        self.account_id = account_id
        self.token = token.strip()

    def get(self, path, **params):
        request = Request(f"{GRAPH}/{path}?{urlencode(params)}")
        request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        try:
            with urlopen(request, timeout=30) as response:
                payload = json.load(response)
        except HTTPError as exc:
            with exc:
                try:
                    payload = json.load(exc)
                except ValueError:
                    payload = {}
            check_error(payload, exc.code)
        except (OSError, HTTPException, ValueError):
            raise CollectionError("Graph request failed or returned invalid JSON.") from None
        check_error(payload)
        return payload

    def edge(self, path, fields, page=None):
        if page is None:
            page = self.get(path, fields=fields)
        seen = set()
        while True:
            if not isinstance(page.get("data"), list):
                raise CollectionError("Missing Graph data list.")
            yield from page["data"]
            paging = page.get("paging", {})
            if not paging.get("next"):
                return
            after = paging["cursors"]["after"]
            if not after or after in seen:
                raise CollectionError("Invalid Graph pagination cursor.")
            seen.add(after)
            page = self.get(path, fields=fields, after=after)

    def discover(self, username, fields, after=None):
        media = f"media.after({after})" if after else "media"
        query = (f"business_discovery.username({username})"
                 f"{{{PROFILE_FIELDS},{media}{{{fields}}}}}")
        profile = self.get(self.account_id, fields=query).get("business_discovery")
        if not profile:
            raise CollectionError("Business Discovery unavailable for this account.")
        return profile

    def discovery_posts(self, profile, fields):
        # Nested Business Discovery edges may return cursors without a next URL.
        seen = set()
        while True:
            page = profile["media"]
            if not isinstance(page.get("data"), list):
                raise CollectionError("Missing Business Discovery media list.")
            yield from page["data"]
            after = page.get("paging", {}).get("cursors", {}).get("after")
            if not after or not page["data"]:
                return
            if after in seen:
                raise CollectionError("Repeated Business Discovery cursor.")
            seen.add(after)
            profile = self.discover(profile["username"], fields, after)

    def comments(self, media_id):
        fields = f"{COMMENT_FIELDS},replies{{{COMMENT_FIELDS}}}"
        for comment in self.edge(f"{media_id}/comments", fields):
            replies = comment.get("replies", {"data": []})
            yield comment, self.edge(f"{comment['id']}/replies", COMMENT_FIELDS, replies)


def download(url, path: Path):
    """Keep signed image URLs and Graph credentials out of logs and files."""
    if path.exists():
        return
    if not url or not url.startswith("https://"):
        raise CollectionError(f"No HTTPS image available for {path.name}.")
    temp = None
    try:
        with urlopen(url, timeout=30) as response:
            if not response.headers.get_content_type().startswith("image/"):
                raise CollectionError(f"Invalid image response for {path.name}.")
            with NamedTemporaryFile(dir=path.parent, delete=False) as output:
                temp = Path(output.name)
                copyfileobj(response, output)
                size = response.headers.get("Content-Length")
                if not output.tell() or (size and output.tell() != int(size)):
                    raise CollectionError(f"Incomplete image for {path.name}.")
        temp.replace(path)
    except (OSError, HTTPException, ValueError):
        raise CollectionError(f"Download failed for {path.name}.") from None
    finally:
        if temp:
            temp.unlink(missing_ok=True)
