# Collecting data from Instagram

The collector uses the [Instagram API with Facebook Login](https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api)
on [Graph API v26.0](https://developers.facebook.com/docs/graph-api/changelog/versions).
It no longer reads Instaloader sessions. Python 3.11+ with SSL is sufficient.
There are no third-party runtime or test dependencies.

| Target | Available collection |
| --- | --- |
| Professional account selected by `IG_USER_ID` | Posts, images, available counts, comment text and replies with comment permission |
| Other eligible public Business or Creator accounts | [Business Discovery](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery/) posts, images and available counts. No comment threads |
| Personal accounts | Unsupported |

Instagram does not provide a general list of accounts that liked a post through this API.
`src/insta-like-scraper.py` exits with an error and leaves existing pickles alone.
The full collector records aggregate like counts where available.

## Setup

1. Use a Meta app configured for Instagram API with **Facebook Login** and a professional Instagram account linked to a Facebook Page.
2. Obtain a Facebook user access token for someone who manages that Page. Request
   `instagram_basic` and `pages_read_engagement`, plus `instagram_manage_insights`
   for Business Discovery and `instagram_manage_comments` for comment collection.
   Page discovery uses `pages_show_list`. Check the app dashboard for additional
   access or App Review requirements for your Page roles and users.
3. In Graph API Explorer, request `GET /me/accounts?fields=name,instagram_business_account{id,username}`.
   Use the linked `instagram_business_account.id` for `IG_USER_ID`. The Page ID
   and legacy Instaloader IDs are different identifiers.
4. Supply the token through the environment or your worker's secret manager.
   The example below prompts without storing the token in shell history. Run in Bash from the repo root.

```bash
bash scripts/install-requirements.sh
export IG_USER_ID='replace-with-numeric-instagram-account-id'
read -rs -p 'Facebook user access token: ' IG_ACCESS_TOKEN
export IG_ACCESS_TOKEN
printf '\n'
```

Set `PYTHON` to select an interpreter other than `python3` for the shell scripts.
On Ubuntu the installer can install a missing system Python using apt and sudo.

## Run

Put one Instagram handle per line in `data/raw/ids.txt`, including your linked
handle if you want its comments. Blank lines and duplicates are ignored.
Run `bash scripts/runscraper.sh` for full collection. To try the sample targets
without modifying the archived files, run the following command.

```bash
bash scripts/runscraper.sh --ids testdata/ids.txt --output data/raw
```

For metadata only, run `python3 src/scraper.py`. It reads the original headerless
single-column `data/processed/insta-ids.csv` and accepts the same flags.
Use separate output directories to retain both metadata formats. A rerun
replaces matching text and comment files, reuses existing images and leaves
old files in place. Use a fresh directory for a clean snapshot.

Each handle has its own directory under the output root (default `data/raw`).

- `id` contains the profile's Graph ID.
- `<shortcode>.txt` uses `xxFLDxx` between shortcode, UTC date, handle and caption.
  Full collection appends likes and comments. Missing counts are blank.
- `<shortcode>.jpg` or `<shortcode>_1.jpg` etc. contain images. Carousel numbers
  follow original positions, skipping videos. The profile picture, when supplied,
  is saved as `profile_pic.jpg`.
- `<shortcode>_comments.json` contains accessible comments with replies in
  `answers`. Owner fields depend on what Meta returns. Instagram-scoped IDs
  may differ from archived IDs. The collector warns when Business Discovery
  cannot supply comment threads and skips those files.

Only collect and retain data within your approved access. The API controls
history, hidden fields and quotas. Failures produce a nonzero exit and may leave
partial output. For token errors, renew the token. For rate limits, wait before
retrying. The runner normally leaves the machine running. On a Google Cloud
worker with persistent storage, set both `WORKER_INSTANCE` and `WORKER_ZONE`
to stop it with the authenticated gcloud CLI after a successful run.

## Tests

Run `python3 -m unittest discover -s tests -v`. The tests simulate Graph and CDN
responses and compare output against archived data. They need no credentials.
