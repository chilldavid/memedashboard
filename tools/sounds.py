#!/usr/bin/env python3
"""Fast-spreading TikTok sounds and formats, found from broad searches.

TikTok trends often travel as an AUDIO, not a name: "Huss" (Nov 2026) was a
sound used in 69,000 videos within 5 days, with its own coin. TikTok's own
trending-sounds pages are down, so this tool samples recent videos with a few
broad searches and ranks the sounds in them:

- Every TikTok id encodes when it was created (id >> 32 = unix seconds), so we
  know each sound's age.
- `user_count` = how many videos use the sound.
- A YOUNG sound (under 3 weeks) with many videos per day is a format spreading
  right now. Old chart songs are skipped.

It also lists hashtags that several different accounts use in the sample
(formats like #inthistown).

Costs about 1 ScrapeCreators credit per query (default 8 queries, plus 2 per --event:
"<event> streamer" and "<event> funny" over the past week).

Usage:
    python3 tools/sounds.py
    python3 tools/sounds.py --event "gta 6"          # also search a big event over the past week
    python3 tools/sounds.py --queries "trend,meme,roblox" --max-age 21
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import time
import urllib.parse
import urllib.request

SC = "https://api.scrapecreators.com/v1/tiktok/search/keyword"
KEY = {"x-api-key": "proxy-injected"}  # the network proxy swaps in the real key
DEFAULT_QUERIES = ["new trend", "trend", "meme", "roblox", "trending sound", "dance trend", "slang", "edit"]
COMMON_TAGS = {
    "fyp", "foryou", "foryoupage", "fypシ", "fypシ゚viral", "viral", "viralvideo", "trending", "trend", "funny",
    "meme", "memes", "xyzbca", "xycba", "xyzcba", "fy", "fypage", "tiktok", "comedy", "relatable", "edit",
    "capcut", "duet", "foru", "parati", "explore", "explorepage", "4u", "dance", "newtrend", "roblox", "humor",
}
NOW = time.time()


def created(id_str: str | None) -> float | None:
    try:
        return int(id_str) >> 32
    except (TypeError, ValueError):
        return None


def search(query: str, window: str = "yesterday") -> list[dict]:
    url = SC + "?" + urllib.parse.urlencode({"query": query, "date_posted": window, "sort_by": "relevance"})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **KEY})
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.load(resp)
    return [item.get("aweme_info") or item for item in data.get("search_item_list") or []]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", help="comma-separated search terms")
    ap.add_argument("--max-age", type=float, default=21, help="only sounds younger than this many days")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--event", help="comma-separated big events going on now (e.g. \"gta 6,thanksgiving\"); "
                    "searched over the past week to find the people, characters and clips inside them")
    args = ap.parse_args()
    queries = [(q.strip(), "yesterday") for q in args.queries.split(",")] if args.queries else \
        [(q, "yesterday") for q in DEFAULT_QUERIES]
    for e in (args.event or "").split(","):
        if e.strip():
            queries += [(e.strip() + " streamer", "this-week"), (e.strip() + " funny", "this-week")]

    sounds: dict[str, dict] = {}
    tags: dict[str, dict] = collections.defaultdict(lambda: {"accounts": set(), "plays": 0, "example": ""})
    for q, window in queries:
        try:
            videos = search(q, window)
        except Exception as err:
            print(f"(search '{q}' failed: {err})")
            continue
        for v in videos:
            author = (v.get("author") or {}).get("unique_id", "?")
            plays = (v.get("statistics") or {}).get("play_count") or 0
            link = f"https://www.tiktok.com/@{author}/video/{v.get('aweme_id')}"
            m = v.get("music") or {}
            sid = m.get("id_str") or str(m.get("id") or "")
            born = created(sid)
            if sid and born:
                s = sounds.setdefault(sid, {"title": m.get("title") or "?", "author": m.get("author") or "?",
                                            "videos": 0, "born": born, "accounts": set(), "plays": 0,
                                            "example": link, "best": 0, "desc": ""})
                s["videos"] = max(s["videos"], m.get("user_count") or 0)
                s["accounts"].add(author)
                s["plays"] += plays
                if plays > s["best"]:
                    s["best"], s["example"] = plays, link
                    s["desc"] = " ".join((v.get("desc") or "").split())[:90]
            for t in v.get("text_extra") or []:
                name = (t.get("hashtag_name") or "").lower()
                if name and name not in COMMON_TAGS:
                    tags[name]["accounts"].add(author)
                    tags[name]["plays"] += plays
                    if not tags[name]["example"]:
                        tags[name]["example"] = link

    young = []
    for sid, s in sounds.items():
        age = max((NOW - s["born"]) / 86400, 0.25)
        if age <= args.max_age and s["videos"] >= 500:
            young.append((s["videos"] / age, age, sid, s))
    young.sort(reverse=True)

    print(f"## Fast-spreading TikTok sounds (under {args.max_age:.0f} days old), from {len(queries)} searches "
          f"of yesterday's videos")
    print("Videos per day = how many videos use the sound, divided by its age. Look up anything above about "
          "2,000 a day: what is the format, is there a word or character people repeat, is there a coin?")
    for rate, age, sid, s in young[: args.top]:
        print(f"- {rate:,.0f} videos/day ({s['videos']:,} videos, sound {age:.1f} days old): "
              f"\"{s['title']}\" by {s['author']} :: https://www.tiktok.com/music/x-{sid}")
        print(f"    seen from {len(s['accounts'])} accounts in the sample; top example ({s['best']:,} plays): "
              f"{s['desc']} :: {s['example']}")
    if not young:
        print("(no young sounds found)")

    print("\n## Hashtags used by several different accounts in the sample")
    ranked = sorted(tags.items(), key=lambda kv: (len(kv[1]["accounts"]), kv[1]["plays"]), reverse=True)
    for name, t in [kv for kv in ranked if len(kv[1]["accounts"]) >= 3][:20]:
        print(f"- #{name}: {len(t['accounts'])} accounts, {t['plays']:,} plays :: {t['example']}")
    print("\nA hashtag that is a PERSON (a streamer, creator or celebrity) or a character, used by many accounts,"
          " is a lead: who is it, what is the clip, and is there a coin?")


if __name__ == "__main__":
    main()
