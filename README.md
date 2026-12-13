# Collecting data from Instagram

The three original collectors use [Instaloader](https://instaloader.github.io/)
4.16.1. They use an Instagram login and Instaloader's local session files.
No Meta developer app or Graph API token is needed.

## Install

Use Python 3.11 or newer. From the repository root run the following commands.

```bash
bash scripts/install-requirements.sh
.venv/bin/instaloader --version
```

The installer creates a virtual environment and installs the pinned package
from `requirements.txt`. Set `PYTHON` on the install command to choose the
interpreter. The examples below use the resulting virtual environment.

## Set up a session for authenticated collection

Set `IG_USERNAME` to **your own** Instagram username in each shell that runs
collection. Alternatively, pass `--login USERNAME` to each command.
If you already have a working Instaloader session, skip the login script.

```bash
export IG_USERNAME='your-login-username'
.venv/bin/python src/login.py
```

Run `src/login.py` only to create or refresh a session. It uses Instaloader's
interactive password and two-factor prompts and verifies the account before
saving to Instaloader's default location. Keep session files private and
load only trusted sessions you created yourself. Collectors never request
passwords or overwrite saved sessions. They stop if verification fails.

If Instagram requires a checkpoint, the script tries to open the Instagram
verification page and stops. Keep checkpoint links private. A redirect to the
home feed leaves Instaloader's separate login unresolved. This behavior has
also been [reported upstream](https://github.com/instaloader/instaloader/issues/2728).
Check the Instagram app on your phone for a matching
[login request](https://about.fb.com/news/2021/07/keeping-instagram-safe-and-secure/).
Approve only a request you recognize. If there is no prompt, stop password
attempts. Retry authenticated collection only after completing verification.

## Try one post

The positional argument selects the account to collect from. Use the first
command with a verified session to collect available comment threads. Use
the second command for a public post without login or comment threads.

```bash
.venv/bin/python src/demo.py nyctourism
.venv/bin/python src/demo.py --public nyctourism
```

Both commands create a fresh folder under `data/demo/` and verify the saved
account ID and post metadata. The public run on 13 December 2026 returned
[post DgaXOlapbjF](https://www.instagram.com/p/DgaXOlapbjF/) with seven
JPEGs, a caption and engagement counts. Results change over time.
Downloaded data stays local and is ignored by Git.

## Batch collection

Use one handle per line, without a header. Blank lines and duplicates are
ignored. Supply your login username with `--login` or `IG_USERNAME`.
For unattended workers, run session setup under the same OS user first.

```bash
export IG_USERNAME='your-login-username'
bash scripts/runscraper.sh --ids data/raw/ids.txt
.venv/bin/python src/insta-like-scraper.py --ids data/raw/ids.txt
.venv/bin/python src/scraper.py --ids data/processed/insta-ids.csv
```

- The runner calls `src/insta-comment-scraper.py` to collect profile IDs,
  profile photos, post images, captions, counts and available comment threads.
  Videos and video thumbnails are skipped. Each post's `<shortcode>.txt`
  separates shortcode, UTC timestamp, author, caption, likes and comment
  count with `xxFLDxx`. Instaloader writes available comments and replies to
  `<shortcode>_comments.json`.
- The liker script reads downloaded post filenames and saves the available
  user IDs by shortcode in `<handle>-likes.p`. A failed lookup leaves the
  existing account pickle intact. Only unpickle files you trust.
- The metadata collector writes the first four fields. Give it a separate
  `--output` directory if you want to retain both formats.

All commands above accept `--output` (default `data/raw`). The liker script
uses this directory for both input and output. The sample list at
`testdata/ids.txt` contains several accounts and requests their full histories.
Use the one-post demo for a small check.

Instaloader depends on Instagram's web interfaces. Availability can change
with account access, login challenges, rate limits and Instagram changes.
Use it only for collection you are authorized to perform. A failure can leave
partial files and returns a nonzero status. The runner stops a Google Cloud
worker after success only when `WORKER_INSTANCE` and `WORKER_ZONE` are set.

## Offline tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The tests exercise Instaloader's real metadata writer against archived sample
data. Network calls, browser launches and logins are simulated.
