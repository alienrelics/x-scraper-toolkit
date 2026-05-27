# x-scraper-toolkit

Small tools for reading X (Twitter) and Reddit without hitting their official APIs.

| Tool | What it does | Auth needed? |
|------|--------------|--------------|
| `fxtweet.py` | Fetch a **single tweet** as clean JSON (text, author, engagement, full article body for long-form notes). | No |
| `x_profile.py` | Scrape the **public timeline** of any X handle (recent posts with text, relative date, engagement) by driving a logged-in Chrome session via `agent-browser`. | Yes — logged-in browser |
| `reddit_fetch.py` | Fetch Reddit threads, search results, or subreddit top posts as markdown via Reddit's public `.json` endpoint. Supports batch URLs and deep-fetch (full comment trees for top-N results). | No |

All plug-and-play. No API keys, no dev accounts, no paid services.

---

## What's working / what's not (2026-05 reality check)

X aggressively blocks scrapers. These are the methods that still work:

- **`api.fxtwitter.com`** — free embed proxy designed for Discord/Telegram unfurls. Returns clean JSON for any public tweet by ID. No auth.
- **`agent-browser` driving real Chrome** — the only reliable way to read profile timelines. RSSHub is dead (main host 404s, mirrors 503). Exa doesn't index x.com content. Direct WebFetch on x.com returns 402.

Don't bother retrying any of these — they're all broken:
- `fxtwitter.com/i/status/...` HTML (redirects back to x.com)
- `vxtwitter.com/...` HTML (same)
- `rsshub.app/twitter/user/<handle>`
- Direct `curl` / `WebFetch` on `x.com`

---

## Install

```bash
git clone <this repo>
cd x-scraper-toolkit
pip install -r requirements.txt
```

For `x_profile.py` you also need `agent-browser` (a Node CLI that drives Chrome via CDP):

```bash
npm install -g agent-browser
agent-browser --help
```

You must be **logged in** to X in the Chrome profile that `agent-browser` uses. First run, do:

```bash
agent-browser open https://x.com/login
# log in normally in the browser window that opens
```

After that, `agent-browser` reuses the session for all profile scrapes.

---

## Usage

### 1. Read a single tweet

```bash
python fxtweet.py 1234567890123456789
```

or pass a full URL:

```bash
python fxtweet.py https://x.com/someone/status/1234567890123456789
```

Output: pretty-printed JSON with `text`, `author`, `likes`, `views`, `bookmarks`, and (for long-form notes) the full `article.content.blocks` body.

Add `--text-only` to get just the body:

```bash
python fxtweet.py 1234567890123456789 --text-only
```

### 2. Reddit — thread, search, or subreddit top

Single thread with full comment tree:

```bash
python reddit_fetch.py --url https://www.reddit.com/r/Python/comments/xxx/some-slug/
```

Search across all of Reddit (or restrict to a sub):

```bash
python reddit_fetch.py --query "claude code tips" --t week --limit 25
python reddit_fetch.py --query "rate limit" --subreddit ClaudeAI --t month
```

Top posts from a subreddit:

```bash
python reddit_fetch.py --subreddit Python --t day --limit 25
```

Deep mode — also pull full comment trees for the top N results:

```bash
python reddit_fetch.py --query "best ide for python" --deep --deep-n 5
```

Batch — one URL per line in a file:

```bash
python reddit_fetch.py --urls-file my-threads.txt
```

Output: markdown saved to `./out/YYYY-MM-DD-reddit-<slug>.md`, also echoed to stdout (suppress with `--quiet`). Override path with `--out my-file.md`.

Reddit rate-limits to ~60 req/min/IP — the script sleeps 2s between requests automatically. A generic User-Agent will get 429'd; the script ships with a unique one.

### 3. Scrape an X handle's recent timeline

```bash
python x_profile.py elonmusk
```

Multiple handles in one run:

```bash
python x_profile.py elonmusk karpathy simonw --scrolls 6 --out ./out
```

Output: `./out/<handle>_<timestamp>.json` with parsed posts:

```json
[
  {
    "source_handle": "elonmusk",
    "date_relative": "2h",
    "body": "tweet text here",
    "extracted_urls": ["https://t.co/..."]
  }
]
```

Flags:
- `--scrolls N` — how many times to scroll the profile (default 4, ~3-5 posts per scroll)
- `--out DIR` — output directory (default `./out`)
- `--raw` — also dump the raw scraped page text (useful for debugging the parser)

---

## How `x_profile.py` works

1. `agent-browser open https://x.com/<handle>`
2. Scroll N times, dumping `main` element text after each scroll.
3. Parse the dumped text using the header anchor pattern X uses:

   ```
   <display name>
   @<handle>
   ·
   <relative date>
   <body lines...>
   <4 metric numbers — replies / retweets / likes / views>
   ```

4. Extract URLs from the body. Return a list of dicts.

The parser is anchored to the `@handle` + `·` + date triple, which is stable across X redesigns since 2023. If X changes that layout, the parser breaks and `--raw` lets you re-write it.

---

## Limitations

- **Individual tweet URLs aren't in the text dump.** `x_profile.py` only knows the profile URL. To get a per-tweet permalink you'd need to scrape DOM (open issue — PRs welcome).
- **Logged-in scraping risk.** Any browser automation on X can get the account flagged. Use a dedicated burner account or accept the risk.
- **Replies / threads not separated.** The parser returns top-level posts; threaded replies appear as separate items.
- **Rate.** No artificial throttling — agent-browser is naturally slow (~5-10s per scroll). 4 scrolls × 5 handles ≈ 2-3 min.

---

## License

MIT. Use at your own risk; X's ToS prohibits scraping. This is published for personal-research and educational use.
