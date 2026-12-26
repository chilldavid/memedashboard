#!/usr/bin/env python3
"""TikTok videos whose creators say they just blew up ("why is this blowing up").

Built after Grapes in mouth / $Grapeify (26 Dec 2026). AI edits that stuff
anyone's mouth with green grapes spread on TikTok from 20-21 Dec; the
@zom._bixxe video (21 Dec, 1.36M plays) carried the caption "edit: why is
this blowing up it was just supposed to be a random post". The videos used
the plain tag #grapes with many different sounds, so the sound tracker and
the trend sites never saw it, and the first scan to list it was 26 Dec.

When a video takes off, its creator edits the caption: "why is this blowing
up", "didn't expect this to blow up", "this blew up". Searching those
phrases returns videos that went viral in the last day or week, whatever
they are about. This tool lists the ones over --min plays, newest first,
with their hashtags, and flags PLAIN-WORD tags (#grapes, not #fyp): a plain
word that several of these videos share is a fresh meme and a likely ticker.

Costs about 1 ScrapeCreators credit per search (default 8).

Usage:
    python3 tools/blowups.py [--min 100000] [--days 4]
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import urllib.parse
import urllib.request

SC = "https://api.scrapecreators.com/v1/tiktok/search/keyword"
KEY = {"x-api-key": "proxy-injected"}  # the network proxy swaps in the real key
PHRASES = ["why is this blowing up", "why did this blow up", "didn't expect this to blow up", "this blew up"]
# Tags that say nothing about the content.
FILLER = re.compile(
    r"^(fyp\S*|foryou\S*|for\S*you\S*|viral\S*|trend\S*|tiktok\S*|xyz\S*|blow\S*|plsblow\S*|funny\S*|meme\S*|"
    r"edit\S*|capcut\S*|explore\S*|4u|fy|fy\S|real\S*|relatable|humor|comedy|lol|shitpost\S*|brainrot|"
    r"creatorsearchinsights|duet|stitch|greenscreen|pov|ai|aitrend|chatgpt|christmas\S*|fürdich|parati)$", re.I)
NOW = dt.datetime.now(dt.timezone.utc)


def search(query: str, window: str) -> list[dict]:
    url = SC + "?" + urllib.parse.urlencode({"query": query, "date_posted": window, "sort_by": "relevance"})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **KEY})
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.load(resp)
            return [item.get("aweme_info") or item for item in data.get("search_item_list") or []]
        except Exception:
            continue
    return []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min", type=int, default=100_000, help="smallest play count to list")
    ap.add_argument("--days", type=float, default=4, help="only videos posted in the last N days")
    args = ap.parse_args()
    seen: dict[str, dict] = {}
    for phrase in PHRASES:
        for window in ("yesterday", "this-week"):
            for v in search(phrase, window):
                vid = str(v.get("aweme_id") or "")
                plays = (v.get("statistics") or {}).get("play_count") or 0
                when = dt.datetime.fromtimestamp(v.get("create_time") or 0, dt.timezone.utc)
                if not vid or plays < args.min or (NOW - when).days > args.days:
                    continue
                author = (v.get("author") or {}).get("unique_id", "?")
                tags = [t.get("hashtag_name", "").lower() for t in v.get("text_extra") or [] if t.get("hashtag_name")]
                seen[vid] = {"when": when, "plays": plays, "author": author, "tags": tags,
                             "desc": " ".join((v.get("desc") or "").split()),
                             "url": f"https://www.tiktok.com/@{author}/video/{vid}"}

    plain = collections.defaultdict(set)
    for v in seen.values():
        for t in v["tags"]:
            if not FILLER.match(t) and t != v["author"].lower():
                plain[t].add(v["author"])
    print(f"## TikTok videos that just blew up (creator says so), {args.min:,}+ plays, last {args.days:.0f} days")
    print("Grapes in mouth (26 Dec) first showed as '#funny #grapes edit: why is this blowing up' (1.36M plays, "
          "21 Dec), days before any scan listed it. For each video: what is the joke, is it a FORMAT others copy "
          "(search the plain word on TikTok this-week: 5+ accounts = a trend), and coin-check the plain word.")
    for v in sorted(seen.values(), key=lambda v: v["when"], reverse=True):
        words = [t for t in v["tags"] if not FILLER.match(t)][:5]
        age = (NOW - v["when"]).total_seconds() / 3600
        print(f"- {v['plays']:,} plays, {age:.0f}h old, @{v['author']}: {v['desc'][:140]}"
              f"{'  [plain tags: #' + ' #'.join(words) + ']' if words else ''} :: {v['url']}")
    if not seen:
        print("(nothing over the play floor)")
    shared = {t: a for t, a in plain.items() if len(a) >= 2}
    if shared:
        print("\n### Plain-word tags shared by 2+ of these videos (strong lead)")
        for t, a in sorted(shared.items(), key=lambda kv: -len(kv[1])):
            print(f"- #{t}: {len(a)} accounts")


if __name__ == "__main__":
    main()
