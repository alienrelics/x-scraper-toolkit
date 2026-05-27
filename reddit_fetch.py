#!/usr/bin/env python
"""
reddit_fetch.py — Pull Reddit data via the public JSON endpoint.

Why: Reddit exposes `.json` on every URL — no API key, no OAuth, no client ID
needed. You just need a real User-Agent (generic ones get 429'd) and basic
rate limiting (~60 req/min/IP).

Four modes:
  --url <url>              Fetch a single thread with full comment tree
  --query "keywords"       Search across all of Reddit (or within --subreddit)
  --subreddit <name>       Top posts from a subreddit
  --urls-file <path>       Batch: fetch many threads from a file (one URL/line)

Output: markdown to stdout, or --out <path> to save. When --out is omitted,
files go to ./out/YYYY-MM-DD-reddit-<slug>.md.

Usage:
    python reddit_fetch.py --url https://www.reddit.com/r/Python/comments/xxx/
    python reddit_fetch.py --query "claude code tips" --t week --limit 25
    python reddit_fetch.py --subreddit Python --t day --deep --deep-n 5
    python reddit_fetch.py --urls-file my-threads.txt
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# Reddit will 429 a generic UA. Use anything descriptive and unique.
UA = "reddit-fetch-toolkit/1.0 (+https://github.com/)"
BASE = "https://www.reddit.com"
SLEEP = 2.0  # seconds between requests (Reddit ~60/min/IP)

DEFAULT_OUT_DIR = Path("./out")


def http_get_json(url: str, timeout: int = 20) -> dict | list:
    # Reddit's edge will 403 stripped-down urllib requests. Sending a fuller
    # header set that matches a normal HTTP client gets through reliably.
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json, */*;q=0.1",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "identity",
        "Connection": "keep-alive",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    return json.loads(body)


def slugify(text: str, max_len: int = 60) -> str:
    text = re.sub(r"[^\w\s-]", "", text.lower())
    text = re.sub(r"[\s_-]+", "-", text).strip("-")
    return text[:max_len] or "reddit"


def normalize_url(url: str) -> str:
    """Strip query/fragment, ensure .json suffix, route through www.reddit.com."""
    parsed = urllib.parse.urlparse(url)
    path = parsed.path.rstrip("/")
    if not path.endswith(".json"):
        path += ".json"
    return f"https://www.reddit.com{path}"


def format_comment(c: dict, depth: int = 0) -> str:
    if c.get("kind") != "t1":
        return ""
    d = c["data"]
    body = (d.get("body") or "").strip()
    if not body or body in ("[removed]", "[deleted]"):
        return ""
    author = d.get("author", "[unknown]")
    score = d.get("score", 0)
    indent = "  " * depth
    out = [f"{indent}- **u/{author}** ({score}): {body}"]
    replies = d.get("replies")
    if isinstance(replies, dict):
        for child in replies.get("data", {}).get("children", []):
            sub = format_comment(child, depth + 1)
            if sub:
                out.append(sub)
    return "\n".join(out)


def render_thread(listing: list) -> dict:
    """Listing is [post_listing, comments_listing]."""
    post = listing[0]["data"]["children"][0]["data"]
    comments = listing[1]["data"]["children"]
    title = post.get("title", "(no title)")
    subreddit = post.get("subreddit", "")
    author = post.get("author", "")
    score = post.get("score", 0)
    num_comments = post.get("num_comments", 0)
    created = dt.datetime.fromtimestamp(post.get("created_utc", 0)).strftime("%Y-%m-%d %H:%M")
    selftext = (post.get("selftext") or "").strip()
    permalink = post.get("permalink", "")
    url = f"https://www.reddit.com{permalink}"

    comment_blocks = []
    for c in comments:
        rendered = format_comment(c)
        if rendered:
            comment_blocks.append(rendered)

    md = [
        f"## [{title}]({url})",
        f"*r/{subreddit} • u/{author} • {score} pts • {num_comments} comments • {created}*",
        "",
    ]
    if selftext:
        md.append(selftext)
        md.append("")
    if comment_blocks:
        md.append("### Top Comments")
        md.append("")
        md.extend(comment_blocks)
    md.append("")
    return {
        "title": title,
        "subreddit": subreddit,
        "score": score,
        "num_comments": num_comments,
        "markdown": "\n".join(md),
    }


def fetch_thread(url: str) -> dict:
    data = http_get_json(normalize_url(url))
    if not isinstance(data, list):
        raise RuntimeError(f"unexpected shape for thread: {url}")
    return render_thread(data)


def fetch_search(query: str, sort: str = "top", t: str = "month",
                 limit: int = 25, subreddit: str | None = None) -> list[dict]:
    q = urllib.parse.quote(query)
    if subreddit:
        url = f"{BASE}/r/{subreddit}/search.json?q={q}&restrict_sr=1&sort={sort}&t={t}&limit={limit}"
    else:
        url = f"{BASE}/search.json?q={q}&sort={sort}&t={t}&limit={limit}"
    data = http_get_json(url)
    children = data.get("data", {}).get("children", [])
    results = []
    for ch in children:
        d = ch["data"]
        results.append({
            "title": d.get("title", ""),
            "subreddit": d.get("subreddit", ""),
            "score": d.get("score", 0),
            "num_comments": d.get("num_comments", 0),
            "url": f"https://www.reddit.com{d.get('permalink', '')}",
            "created_utc": d.get("created_utc", 0),
            "selftext": (d.get("selftext") or "")[:500],
        })
    return results


def fetch_subreddit_top(subreddit: str, t: str = "week", limit: int = 25) -> list[dict]:
    url = f"{BASE}/r/{subreddit}/top.json?t={t}&limit={limit}"
    data = http_get_json(url)
    children = data.get("data", {}).get("children", [])
    out = []
    for ch in children:
        d = ch["data"]
        out.append({
            "title": d.get("title", ""),
            "subreddit": d.get("subreddit", ""),
            "score": d.get("score", 0),
            "num_comments": d.get("num_comments", 0),
            "url": f"https://www.reddit.com{d.get('permalink', '')}",
            "created_utc": d.get("created_utc", 0),
            "selftext": (d.get("selftext") or "")[:500],
        })
    return out


def render_search(results: list[dict], title: str) -> str:
    md = [f"# {title}", "", f"*{len(results)} results*", ""]
    for i, r in enumerate(results, 1):
        created = dt.datetime.fromtimestamp(r["created_utc"]).strftime("%Y-%m-%d")
        md.append(f"### {i}. [{r['title']}]({r['url']})")
        md.append(f"*r/{r['subreddit']} • {r['score']} pts • {r['num_comments']} comments • {created}*")
        if r["selftext"]:
            md.append("")
            md.append(f"> {r['selftext']}")
        md.append("")
    return "\n".join(md)


def save_output(content: str, out_path: str | None, slug_hint: str) -> Path:
    if out_path:
        p = Path(out_path)
    else:
        date = dt.date.today().isoformat()
        p = DEFAULT_OUT_DIR / f"{date}-reddit-{slugify(slug_hint)}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def cmd_url(args):
    thread = fetch_thread(args.url)
    content = thread["markdown"]
    path = save_output(content, args.out, thread["title"])
    print(f"saved: {path}", file=sys.stderr)
    if not args.quiet:
        print(content)


def cmd_query(args):
    results = fetch_search(args.query, sort=args.sort, t=args.t,
                           limit=args.limit, subreddit=args.subreddit)
    if args.deep:
        depth_n = args.deep_n
        parts = [f"# Reddit Research: {args.query}", "",
                 f"*Deep mode — top {depth_n} threads with full comments*", ""]
        for i, r in enumerate(results[:depth_n], 1):
            time.sleep(SLEEP)
            try:
                thread = fetch_thread(r["url"])
                parts.append(f"---\n\n## Thread {i}")
                parts.append(thread["markdown"])
            except Exception as e:
                parts.append(f"## Thread {i} — FETCH FAILED: {e}\nURL: {r['url']}\n")
        parts.append("---\n")
        parts.append(render_search(results, f"All {len(results)} search results"))
        content = "\n".join(parts)
    else:
        content = render_search(results, f"Reddit Search: {args.query}")
    path = save_output(content, args.out, args.query)
    print(f"saved: {path}", file=sys.stderr)
    if not args.quiet:
        print(content)


def cmd_subreddit(args):
    results = fetch_subreddit_top(args.subreddit, t=args.t, limit=args.limit)
    if args.deep:
        depth_n = args.deep_n
        parts = [f"# r/{args.subreddit} — Top ({args.t})", "",
                 f"*Deep mode — top {depth_n} threads with full comments*", ""]
        for i, r in enumerate(results[:depth_n], 1):
            time.sleep(SLEEP)
            try:
                thread = fetch_thread(r["url"])
                parts.append(f"---\n\n## Thread {i}")
                parts.append(thread["markdown"])
            except Exception as e:
                parts.append(f"## Thread {i} — FETCH FAILED: {e}\nURL: {r['url']}\n")
        parts.append("---\n")
        parts.append(render_search(results, f"All {len(results)} top posts"))
        content = "\n".join(parts)
    else:
        content = render_search(results, f"r/{args.subreddit} — Top ({args.t})")
    path = save_output(content, args.out, f"r-{args.subreddit}")
    print(f"saved: {path}", file=sys.stderr)
    if not args.quiet:
        print(content)


def cmd_urls_file(args):
    urls = [line.strip()
            for line in Path(args.urls_file).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")]
    parts = [f"# Reddit Batch Fetch — {len(urls)} threads", ""]
    for i, url in enumerate(urls, 1):
        if i > 1:
            time.sleep(SLEEP)
        try:
            thread = fetch_thread(url)
            parts.append(f"---\n\n## Thread {i}")
            parts.append(thread["markdown"])
        except Exception as e:
            parts.append(f"## Thread {i} — FETCH FAILED: {e}\nURL: {url}\n")
    content = "\n".join(parts)
    path = save_output(content, args.out, "batch")
    print(f"saved: {path}", file=sys.stderr)
    if not args.quiet:
        print(content)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Fetch Reddit data via the public JSON endpoint.")
    p.add_argument("--out", help="Output file path (default: ./out/YYYY-MM-DD-reddit-<slug>.md)")
    p.add_argument("--quiet", action="store_true", help="don't print markdown to stdout")
    p.add_argument("--deep", action="store_true",
                   help="for search/subreddit: also fetch full comments for top N threads")
    p.add_argument("--deep-n", type=int, default=5,
                   help="how many threads to deep-fetch in --deep mode (default 5)")

    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--url", help="fetch a single thread URL with full comments")
    mode.add_argument("--query", help="search across Reddit (or within --subreddit)")
    mode.add_argument("--subreddit",
                      help="alone: top posts from r/<name>. With --query: restrict search to that sub.")
    mode.add_argument("--urls-file", help="path to file with one Reddit URL per line")

    p.add_argument("--sort", default="top",
                   choices=["top", "hot", "new", "relevance", "comments"],
                   help="search sort (default: top)")
    p.add_argument("--t", default="month",
                   choices=["hour", "day", "week", "month", "year", "all"],
                   help="time filter (default: month)")
    p.add_argument("--limit", type=int, default=25, help="max results (default 25, max 100)")
    return p


def main():
    args = build_parser().parse_args()
    try:
        if args.url:
            cmd_url(args)
        elif args.urls_file:
            cmd_urls_file(args)
        elif args.query:
            cmd_query(args)
        elif args.subreddit:
            cmd_subreddit(args)
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code}: {e.reason}", file=sys.stderr)
        if e.code == 429:
            print("rate limited. wait 60s before retrying, or reduce --limit.", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
