#!/usr/bin/env python3
"""Search TikTok and X through ScrapeCreators (paid, about 1 credit per call).

The API key is not in this file and not in any environment variable. It is
saved on the cloud environment, and the network proxy adds it to requests to
api.scrapecreators.com automatically. This script sends a placeholder header
that the proxy replaces.

Usage:
    python3 tools/social.py tiktok "lemon pig"        # videos from the last 7 days
    python3 tools/social.py tiktok "lemon pig" --day  # only the last 24 hours
    python3 tools/social.py x "space squirrel"         # X posts
    python3 tools/social.py credits                    # credits left (free call)

What each search tells you:
  TikTok  how many recent videos, from how many different accounts, total
          plays, and the oldest and newest upload. Many small accounts posting
          in the last day is the early pattern.
  X       posts mentioning the phrase, with likes, views and time. X search
          here only covers posts Google has indexed, so it can be a few hours
          behind. It is still good for finding who posted first.

Budget: each search costs 1 credit. Stay within the per-scan cap in
SCAN_PLAYBOOK.md.

Only uses the Python standard library.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.parse
import urllib.request

BASE = "https://api.scrapecreators.com"
NOW = dt.datetime.now(dt.timezone.utc)


def call(path: str, **params) -> dict:
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"x-api-key": "proxy-injected", "User-Agent": "meme-radar"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def ago(when: dt.datetime) -> str:
    hours = (NOW - when).total_seconds() / 3600
    return f"{hours:.0f}h ago" if hours < 48 else f"{hours / 24:.0f}d ago"


def tiktok(query: str, window: str) -> None:
    data = call("/v1/tiktok/search/keyword", query=query, date_posted=window, sort_by="relevance", trim="true")
    videos = []
    for item in data.get("search_item_list") or []:
        # Older responses wrap each video in "aweme_info"; trimmed ones are flat.
        a = item.get("aweme_info") or item
        if not a.get("create_time"):
            continue
        author = (a.get("author") or {}).get("unique_id", "?")
        videos.append({
            "when": dt.datetime.fromtimestamp(a["create_time"], dt.timezone.utc),
            "plays": (a.get("statistics") or {}).get("play_count") or 0,
            "likes": (a.get("statistics") or {}).get("digg_count") or 0,
            "author": author,
            "desc": " ".join((a.get("desc") or "").split())[:110],
            "url": f"https://www.tiktok.com/@{author}/video/{a.get('aweme_id')}",
        })
    print(f"## TikTok: \"{query}\" (posted {window}), credits left: {data.get('credits_remaining')}")
    if not videos:
        print("No videos found. Either it is not on TikTok yet, or it goes by another name.\n")
        return
    last_day = [v for v in videos if (NOW - v["when"]).total_seconds() < 86400]
    authors = {v["author"] for v in videos}
    print(f"{len(videos)} videos on the first page from {len(authors)} different accounts, "
          f"{sum(v['plays'] for v in videos):,} plays in total, {len(last_day)} posted in the last 24h. "
          f"Oldest {ago(min(v['when'] for v in videos))}, newest {ago(max(v['when'] for v in videos))}.")
    for v in sorted(videos, key=lambda v: v["plays"], reverse=True)[:8]:
        print(f"- {v['plays']:,} plays, {v['likes']:,} likes, {ago(v['when'])}, @{v['author']}: {v['desc']} :: {v['url']}")
    print()


def x_search(query: str) -> None:
    data = call("/v1/twitter/search/posts", query=query)
    rows = []
    for post in data.get("posts") or []:
        legacy = post.get("legacy") or {}
        user = ((post.get("core") or {}).get("user_results") or {}).get("result") or {}
        handle = (user.get("core") or {}).get("screen_name") or (user.get("legacy") or {}).get("screen_name", "?")
        try:
            when = dt.datetime.strptime(legacy.get("created_at", ""), "%a %b %d %H:%M:%S %z %Y")
        except ValueError:
            continue
        rows.append((when, legacy.get("favorite_count") or 0, int((post.get("views") or {}).get("count") or 0),
                     handle, " ".join((legacy.get("full_text") or "").split())[:160],
                     f"https://x.com/{handle}/status/{post.get('rest_id')}"))
    print(f"## X: \"{query}\" (Google-indexed posts, can lag a few hours), credits left: {data.get('credits_remaining')}")
    if not rows:
        print("No posts found.\n")
        return
    rows.sort(key=lambda r: r[0])
    print(f"Earliest found: {ago(rows[0][0])} by @{rows[0][3]}.")
    for when, likes, views, handle, text, url in rows[:10]:
        print(f"- {when:%d %b %H:%M}Z ({ago(when)}), {likes:,} likes, {views:,} views, @{handle}: \"{text}\" :: {url}")
    print()


def main() -> None:
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    try:
        if args[0] == "credits":
            print(call("/v1/credit-balance").get("message"))
        elif args[0] == "tiktok" and len(args) >= 2:
            tiktok(args[1], "yesterday" if "--day" in args else "this-week")
        elif args[0] == "x" and len(args) >= 2:
            x_search(args[1])
        else:
            sys.exit(__doc__)
    except urllib.error.HTTPError as err:
        print(f"ScrapeCreators error {err.code}. 401/403 means the key is missing or wrong; "
              f"402 means credits ran out. Carry on without it.")


if __name__ == "__main__":
    main()
