#!/usr/bin/env python3
"""TikTok proxy: measure a meme on YouTube instead.

TikTok cannot be read from a scan. But TikTok memes get reposted to YouTube
(mostly as Shorts) within a day or two, and YouTube's public pages show
numbers. This tool answers three questions about a meme:

  How old is it really?    age of the oldest videos found
  Is it still growing?     how many videos were uploaded in the last 2 and 7 days
  Is it organic?           how many different channels used the hashtag

Usage:
    python3 tools/shorts.py "odio el chocolate" "mely rants"

Use the exact phrase people put in captions. Try the original language too.
Numbers are rough: YouTube shows about 20 results per page and rounds ages
("3w ago"). Treat them as small, medium or large, not as exact counts.

Only uses the Python standard library.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
UNIT_DAYS = {"second": 0, "minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365,
             "s": 0, "min": 0, "h": 0, "hr": 0, "d": 1, "w": 7, "wk": 7, "mo": 30, "y": 365, "yr": 365}


def page_data(url: str) -> dict | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        page = resp.read().decode("utf-8", errors="replace")
    match = re.search(r"var ytInitialData = (\{.*?\});</script>", page, re.S)
    return json.loads(match.group(1)) if match else None


def videos(data: dict | None) -> list[dict]:
    found: list[dict] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            video = node.get("videoRenderer")
            if isinstance(video, dict):
                title = "".join(r.get("text", "") for r in video.get("title", {}).get("runs", []))
                found.append({
                    "title": title,
                    "views": video.get("viewCountText", {}).get("simpleText", ""),
                    "age": video.get("publishedTimeText", {}).get("simpleText", ""),
                    "channel": "".join(r.get("text", "") for r in video.get("ownerText", {}).get("runs", [])),
                    "id": video.get("videoId", ""),
                })
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return found


def age_days(text: str) -> int | None:
    match = re.search(r"(\d+)\s*([a-z]+)", text.lower())
    if not match:
        return None
    unit = match.group(2).rstrip("s") if match.group(2) not in ("s",) else "s"
    days = UNIT_DAYS.get(unit, UNIT_DAYS.get(match.group(2)))
    return None if days is None else int(match.group(1)) * days


def view_number(text: str) -> int:
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else 0


def hashtag_line(term: str) -> str:
    tag = re.sub(r"[^\w]", "", term.lower())
    try:
        data = page_data("https://www.youtube.com/hashtag/" + urllib.parse.quote(tag))
    except Exception as err:
        return f"#{tag}: lookup failed ({err})"
    text = json.dumps(data or {})
    match = re.search(r'"([\d.,KM]+ videos? \\u2022 [\d.,KM]+ channels?)"', text)
    if match:
        return f"#{tag}: {match.group(1).encode().decode('unicode_escape')}"
    if "< 100 videos" in text:
        return f"#{tag}: fewer than 100 videos (too small for YouTube to count, or not used as a hashtag)"
    return f"#{tag}: no hashtag page"


def check(term: str) -> None:
    print(f"## {term}")
    print(hashtag_line(term))
    query = urllib.parse.quote_plus(term)
    seen: dict[str, dict] = {}
    for label, suffix in (("relevance", ""), ("newest", "&sp=CAI%253D")):
        try:
            for v in videos(page_data(f"https://www.youtube.com/results?search_query={query}{suffix}")):
                # Keep only results that really mention the phrase, so unrelated videos do not count.
                words = re.findall(r"\w+", term.lower())
                if all(w in v["title"].lower() for w in words[:2]):
                    seen.setdefault(v["id"], v)
        except Exception as err:
            print(f"search ({label}) failed: {err}")
        time.sleep(1)
    matched = list(seen.values())
    if not matched:
        print("No videos with this phrase in the title. Either very new, very small, or named differently.\n")
        return
    ages = [d for d in (age_days(v["age"]) for v in matched) if d is not None]
    last2 = sum(1 for d in ages if d <= 2)
    last7 = sum(1 for d in ages if d <= 7)
    channels = len({v["channel"] for v in matched if v["channel"]})
    total_views = sum(view_number(v["views"]) for v in matched)
    oldest = max(ages) if ages else None
    print(f"{len(matched)} videos with the phrase in the title, from {channels} channels, {total_views:,} views in total")
    print(f"uploaded in the last 2 days: {last2}   last 7 days: {last7}   oldest found: "
          f"{'about ' + str(oldest) + ' days ago' if oldest is not None else 'unknown'}")
    for v in sorted(matched, key=lambda v: view_number(v["views"]), reverse=True)[:8]:
        print(f"- {v['title'][:90]} | {v['views'] or 'no count'} | {v['age'] or '?'} | {v['channel'][:30]}"
              f" :: https://www.youtube.com/watch?v={v['id']}")
    print()


def main() -> None:
    terms = sys.argv[1:]
    if not terms:
        sys.exit(__doc__)
    for term in terms:
        check(term)
        time.sleep(1)


if __name__ == "__main__":
    main()
