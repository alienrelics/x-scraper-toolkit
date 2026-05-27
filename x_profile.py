#!/usr/bin/env python
"""
x_profile.py — Scrape a public X handle's recent timeline via agent-browser.

Why: x.com blocks unauthenticated scrapers. The only reliable way to read
a profile timeline is to drive a real, logged-in Chrome session. This
script wraps the `agent-browser` Node CLI to do that.

Requires:
    npm install -g agent-browser
    (and you must be logged in to X in the Chrome profile agent-browser uses)

Usage:
    python x_profile.py elonmusk
    python x_profile.py elonmusk karpathy simonw
    python x_profile.py elonmusk --scrolls 6 --out ./out
    python x_profile.py elonmusk --raw          # also dump raw page text
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


URL_RE = re.compile(r"https?://[^\s)\]]+")
NUM_RE = re.compile(r"^[\d.,]+[KMB]?$")


def find_agent_browser() -> str:
    """Locate the agent-browser binary on PATH (handles Windows .cmd suffix)."""
    candidate = shutil.which("agent-browser") or shutil.which("agent-browser.cmd")
    if not candidate:
        raise SystemExit(
            "agent-browser not found on PATH.\n"
            "Install with: npm install -g agent-browser"
        )
    return candidate


def ab(binary: str, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        [binary, *args],
        capture_output=True, text=True,
        encoding="utf-8", errors="replace",
        timeout=timeout, shell=False,
    )


def scroll_dump(binary: str, url: str, scrolls: int) -> str:
    """Open URL, scroll N times, return the concatenated text dump."""
    ab(binary, "open", url)
    time.sleep(3)
    ab(binary, "wait", "--load", "networkidle", timeout=30)
    dumps: list[str] = []
    for _ in range(scrolls):
        ab(binary, "scroll", "down", "2500")
        time.sleep(1)
        ab(binary, "wait", "1500")
        r = ab(binary, "get", "text", "main")
        if r.returncode == 0 and r.stdout.strip():
            dumps.append(r.stdout)
    return "\n".join(dumps)


def parse_x_posts(handle: str, raw: str) -> list[dict]:
    """Parse a scraped X profile text dump into individual posts.

    X's text rendering of a profile looks like:
        <display name>
        @<handle>
        ·
        <relative date — "2h", "Mar 4", etc.>
        <body lines...>
        <4 numeric metric lines — replies, retweets, likes, views>

    We anchor on the (@handle, ·, date) triple. Body runs until either
    the next header or 4 consecutive numeric lines.
    """
    lines = [ln.rstrip() for ln in raw.splitlines()]
    posts: list[dict] = []
    handle_at = f"@{handle}"
    n = len(lines)
    i = 0
    while i < n - 4:
        if (lines[i + 1].strip() == handle_at and
                lines[i + 2].strip() == "·"):
            date_line = lines[i + 3].strip()
            j = i + 4
            body_lines: list[str] = []
            while j < n - 3:
                # Next header?
                if (j + 2 < n
                        and lines[j + 1].strip().startswith("@")
                        and lines[j + 2].strip() == "·"):
                    break
                # 4 consecutive numeric lines = metrics block, end of post
                if all(NUM_RE.match(lines[k].strip())
                       for k in (j, j + 1, j + 2, j + 3) if k < n):
                    break
                ln = lines[j].strip()
                if ln in ("Show more", "Quote", "Pinned"):
                    j += 1
                    continue
                if ln.startswith("Replying to"):
                    j += 1
                    continue
                body_lines.append(lines[j])
                j += 1
            body = "\n".join(body_lines).strip()
            if len(body) >= 10:
                posts.append({
                    "source_handle": handle,
                    "date_relative": date_line,
                    "body": body,
                    "extracted_urls": list(set(URL_RE.findall(body))),
                })
            i = j
        else:
            i += 1
    # Dedup (handles posts that appear in multiple scroll dumps)
    seen: dict[str, dict] = {}
    for p in posts:
        key = p["body"][:120]
        seen.setdefault(key, p)
    return list(seen.values())


def scrape_handle(binary: str, handle: str, scrolls: int, out_dir: Path, save_raw: bool) -> list[dict]:
    handle = handle.lstrip("@")
    url = f"https://x.com/{handle}"
    print(f"-> {url}  (scrolls={scrolls})", file=sys.stderr)
    raw = scroll_dump(binary, url, scrolls)
    if save_raw:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        (out_dir / f"{handle}_raw_{ts}.txt").write_text(raw, encoding="utf-8")
    posts = parse_x_posts(handle, raw)
    print(f"   parsed {len(posts)} posts", file=sys.stderr)
    return posts


def main() -> None:
    ap = argparse.ArgumentParser(description="Scrape X profile timelines via agent-browser.")
    ap.add_argument("handles", nargs="+", help="X handles (with or without @)")
    ap.add_argument("--scrolls", type=int, default=4, help="scroll count per profile (default 4)")
    ap.add_argument("--out", default="./out", help="output directory (default ./out)")
    ap.add_argument("--raw", action="store_true", help="also dump raw page text per handle")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    binary = find_agent_browser()

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    all_posts: list[dict] = []
    for handle in args.handles:
        try:
            all_posts.extend(scrape_handle(binary, handle, args.scrolls, out_dir, args.raw))
        except subprocess.TimeoutExpired:
            print(f"   timeout on @{handle}", file=sys.stderr)
        except Exception as e:
            print(f"   error on @{handle}: {e}", file=sys.stderr)

    out_file = out_dir / f"posts_{ts}.json"
    out_file.write_text(
        json.dumps(all_posts, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n{len(all_posts)} posts -> {out_file}", file=sys.stderr)


if __name__ == "__main__":
    main()
