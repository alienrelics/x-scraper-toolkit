#!/usr/bin/env python
"""
fxtweet.py — Fetch a single tweet via the api.fxtwitter.com proxy.

Why: x.com blocks scrapers. fxtwitter is a free embed proxy for
Discord/Telegram unfurls; its API returns clean JSON without auth.

Usage:
    python fxtweet.py 1234567890123456789
    python fxtweet.py https://x.com/anyone/status/1234567890123456789
    python fxtweet.py <id_or_url> --text-only
    python fxtweet.py <id_or_url> --raw            # dump full JSON
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
import urllib.error

# Windows consoles default to cp1252 / cp874 and choke on non-ASCII tweets.
# Force UTF-8 on stdout so foreign-language posts render correctly.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


API = "https://api.fxtwitter.com/i/status/{}"


def extract_tweet_id(s: str) -> str:
    """Accept either a bare numeric ID or any x.com/twitter.com status URL."""
    s = s.strip()
    if s.isdigit():
        return s
    m = re.search(r"/status/(\d+)", s)
    if m:
        return m.group(1)
    raise SystemExit(f"could not extract tweet ID from: {s!r}")


def fetch(tweet_id: str, timeout: int = 15) -> dict:
    req = urllib.request.Request(
        API.format(tweet_id),
        headers={"User-Agent": "fxtweet/1.0 (+https://github.com/)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"HTTP {e.code} from fxtwitter API")
    except urllib.error.URLError as e:
        raise SystemExit(f"network error: {e.reason}")
    if data.get("code") != 200:
        raise SystemExit(f"fxtwitter returned: {data.get('message', data)}")
    return data["tweet"]


def get_full_text(tweet: dict) -> str:
    """Return the best text representation:
      - article body if this is a long-form note
      - raw_text otherwise
      - falling back to text
    """
    article = tweet.get("article")
    if article:
        blocks = article.get("content", {}).get("blocks", [])
        body = "\n".join(b.get("text", "") for b in blocks if b.get("text"))
        return f"{article.get('title', '')}\n\n{article.get('preview_text', '')}\n\n---\n\n{body}".strip()
    raw = tweet.get("raw_text")
    if isinstance(raw, dict) and raw.get("text"):
        return raw["text"]
    return tweet.get("text", "")


def summarize(tweet: dict) -> dict:
    """Strip the JSON down to the fields most callers care about."""
    a = tweet.get("author", {})
    out = {
        "url": tweet.get("url"),
        "author": {
            "name": a.get("name"),
            "screen_name": a.get("screen_name"),
            "followers": a.get("followers"),
            "verified": a.get("verification", {}).get("verified"),
            "description": a.get("description"),
        },
        "created_at": tweet.get("created_at"),
        "text": get_full_text(tweet),
        "engagement": {
            "views": tweet.get("views"),
            "likes": tweet.get("likes"),
            "retweets": tweet.get("retweets"),
            "replies": tweet.get("replies"),
            "bookmarks": tweet.get("bookmarks"),
            "quotes": tweet.get("quotes"),
        },
        "is_long_form": bool(tweet.get("article")),
    }
    if tweet.get("article"):
        out["article_title"] = tweet["article"].get("title")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Fetch a single X tweet as JSON via fxtwitter.")
    ap.add_argument("id_or_url", help="Tweet ID or full x.com status URL")
    ap.add_argument("--text-only", action="store_true", help="print just the tweet body")
    ap.add_argument("--raw", action="store_true", help="print the full unmodified API response")
    args = ap.parse_args()

    tweet = fetch(extract_tweet_id(args.id_or_url))

    if args.text_only:
        sys.stdout.write(get_full_text(tweet))
        return
    if args.raw:
        json.dump(tweet, sys.stdout, ensure_ascii=False, indent=2)
        return
    json.dump(summarize(tweet), sys.stdout, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
