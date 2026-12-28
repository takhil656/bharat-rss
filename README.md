# Bharat RSS

Independent, noncommercial full-text RSS directory for national English Press Information Bureau releases. No AI summaries, no sign-in, no public visitor tracking. Original PIB attribution and direct links are included in each article. The initial catalog reflects PIB's own publisher selector (including historic entries that may publish nothing).

## Deploy on GitHub (free public repository)

1. Create an empty **public** GitHub repository named `bharat-rss`.
2. Upload/push all source files including the hidden `.github/workflows/sync.yml` directory to the `main` branch (do not upload `dist/`).
3. In Settings → Pages, set Source to **GitHub Actions**.
4. In Settings → Actions → General, allow read/write repository permissions if your account requires it. If the account blocks scheduled automation, resolve that with GitHub rather than bypassing restrictions.
5. In Actions, open **Sync PIB and publish Bharat RSS**, then Run workflow. Verify green build and deploy jobs. The dashboard and XML files appear at the Pages deployment URL.

The workflow polls once at minute 17 and 47 of each hour, subject to GitHub scheduling delays. A reader's own refresh interval adds delay. Each source listing is fetched once each run; each unseen recent release is fetched once, up to 12 article requests, at least 3 seconds apart. Initial backfill takes several runs. No parallel scraping or proxy rotation. Old articles are not re-fetched automatically. Up to 750 recent articles are retained; each RSS file exposes up to 50. A feed may be empty if its publisher has no cached releases. Missing articles older than the configurable seven-day backfill window aren't recovered automatically.

## Safety and maintenance

PIB's copyright policy allows reproduction with accurate attribution, excluding third-party content. The parser strips visual styling and scripts, keeps text, tables and safe links, and links to original hosted photos rather than copying them. Review third-party material before redistributing; source rights notices supersede this generator's defaults. Do not claim the feed is official or endorsed.

Robots rules are checked daily and respected. An explicit denial/rate limit stops requests (HTTP 401/403: at least 24 hours; 429: at least 2 hours or Retry-After, whichever is longer). A failed fetch keeps the last verified cache. Set repository Actions variable `PAUSE_PIB=true` or edit `config.json` to pause; disable Actions if needed. The site serves static XML, so reader requests never hit PIB. There is **no guarantee** against rate limits or blocks. Github schedules can stop if the repository is inactive for 60 days and are subject to platform policies. Never use alternate techniques to circumvent an access denial.

## Run locally

Python 3.12+, `pip install -r requirements.txt`, then:
```sh
python -m unittest discover -s tests -v
python bharat.py --offline --base-url http://localhost:8000/
python -m http.server 8000 --directory dist
```
Remove `--offline` to sync the source, respecting the configured request budget. Offline mode regenerates from the cache only. The web dashboard is dependency-free and all links, statuses, counts and OPML are generated from the same data. The public feed service does not need the dashboard to be open.

All government content remains attributed to PIB. The project's code is provided under the MIT license; no government endorsement claimed.
