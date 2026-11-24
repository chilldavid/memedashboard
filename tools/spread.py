#!/usr/bin/env python3
"""Organic spread: topics that MANY DIFFERENT accounts are posting about, with
high engagement, across platforms. This is the core signal of the scans.

The owner (24 Nov 2026): "It's about finding a trend that has many different
users sharing videos that get a lot of engagement across channels. The organic
way that lots of people spread content of a topic or trend, that's what makes
it good." Topic type does not matter (animal, streamer, sound, slang); the
spread pattern does.

Two steps:
1. DISCOVER (about 12 credits). Broad TikTok searches of yesterday's videos.
   From every video take its hashtags, its sound and the 2-3 word phrases in
   its caption. Keep topics that several different accounts use.
2. CONFIRM (about 1 credit per topic, plus 1 per X check). For the top
   candidates, search TikTok for the topic over the past week and measure:
     - big accounts: different accounts whose video on it passed 100k plays
     - accounts: different accounts posting it at all
     - fresh: videos from the last 72 hours (is it still growing?)
     - first big video: how old the wave is
   then check X (several different accounts posting?) and DexScreener (coin?).

Verdicts:
  ORGANIC SPREAD  8+ big accounts within the week AND still fresh posts
  BUILDING        4+ big accounts, or 15+ accounts
  THIN            anything less (one big post is never a trend)
plus NEW (nothing on TikTok older than 3 weeks) or OLDER TOPIC (an evergreen
category like #robloxstory, or something resurfacing). NEW + ORGANIC SPREAD
is the strongest signal there is.

Usage:
    python3 tools/spread.py                         # discover + confirm top 10
    python3 tools/spread.py --confirm 6 --x 3       # cheaper
    python3 tools/spread.py --topics "nickeh30,huss" # confirm only these
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coincheck  # noqa: E402

SC = "https://api.scrapecreators.com"
KEY = {"x-api-key": "proxy-injected", "User-Agent": "meme-radar"}  # the proxy swaps in the real key
NOW = time.time()
DISCOVERY = ["viral", "funny", "meme", "trend", "new trend", "everyone is posting", "pov", "edit",
             "roblox", "slang", "why is everyone", "brainrot"]
GENERIC_TAGS = {
    "fyp", "foryou", "foryoupage", "fypシ", "fypシ゚viral", "fypシ゚", "viral", "viralvideo", "viralvideos", "trending",
    "trend", "trends", "funny", "funnyvideos", "meme", "memes", "xyzbca", "xycba", "xyzcba", "fy", "fypage",
    "tiktok", "comedy", "relatable", "edit", "edits", "capcut", "duet", "foru", "parati", "explore",
    "explorepage", "4u", "dance", "newtrend", "humor", "pov", "brainrot", "fyppppppppppppppppppppppp", "blowthisup",
    "goviral", "funnymoments", "lol", "creatorsearchinsights", "trendingvideo", "trending_video", "video",
    "foryourpage", "fypviral", "viraltiktok", "tiktokviral", "memesdaily", "funnymemes", "slang", "roblox",
    "robloxfyp", "gaming", "animation", "storytime", "cute", "cat", "cats", "dog", "dogs", "animals",
}
STOP = set("""a an the and or but if of to in on at for with from by is are was were be been being it its this
that these those i me my we our you your he him his she her they them their what who whom which when where why how
not no so too very just only also than then there here up down out over again more most some any all each every
can will would should could do does did done have has had get got go going gone like lol omg bro pov when im dont
cant its ur u yo hey wait one two new video part day time people guys""".split())


def call(path: str, **params) -> dict:
    url = SC + path + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(urllib.request.Request(url, headers=KEY), timeout=90) as resp:
        return json.load(resp)


def tiktok(query: str, window: str) -> list[dict]:
    data = call("/v1/tiktok/search/keyword", query=query, date_posted=window, sort_by="relevance")
    out = []
    for item in data.get("search_item_list") or []:
        a = item.get("aweme_info") or item
        stats = a.get("statistics") or {}
        author = (a.get("author") or {}).get("unique_id", "?")
        out.append({
            "author": author,
            "plays": stats.get("play_count") or 0,
            "likes": stats.get("digg_count") or 0,
            "when": a.get("create_time") or 0,
            "desc": " ".join((a.get("desc") or "").split()),
            "tags": {(t.get("hashtag_name") or "").lower() for t in a.get("text_extra") or [] if t.get("hashtag_name")},
            "sound": (a.get("music") or {}),
            "url": f"https://www.tiktok.com/@{author}/video/{a.get('aweme_id')}",
        })
    return out


def phrases(text: str) -> set[str]:
    words = [w for w in re.findall(r"[a-z0-9']+", re.sub(r"#\S+|@\S+", " ", text.lower())) if len(w) > 1]
    out = set()
    for n in (2, 3):
        for i in range(len(words) - n + 1):
            gram = words[i:i + n]
            if gram[0] in STOP or gram[-1] in STOP or sum(w in STOP for w in gram) > 1:
                continue
            out.add(" ".join(gram))
    return out


def discover(queries: list[str], top: int) -> list[str]:
    by_key: dict[str, dict] = collections.defaultdict(lambda: {"authors": set(), "plays": 0})
    sounds: dict[str, dict] = {}
    for q in queries:
        try:
            videos = tiktok(q, "yesterday")
        except Exception as err:
            print(f"(discovery search '{q}' failed: {err})")
            continue
        for v in videos:
            keys = {"#" + t for t in v["tags"] if t not in GENERIC_TAGS and len(t) > 2} | phrases(v["desc"])
            for k in keys:
                by_key[k]["authors"].add(v["author"])
                by_key[k]["plays"] += v["plays"]
            m = v["sound"]
            sid = m.get("id_str") or ""
            if sid.isdigit():
                s = sounds.setdefault(sid, {"title": m.get("title") or "?", "videos": 0, "authors": set(),
                                            "born": int(sid) >> 32, "url": v["url"]})
                s["videos"] = max(s["videos"], m.get("user_count") or 0)
                s["authors"].add(v["author"])

    ranked = sorted(by_key.items(), key=lambda kv: (len(kv[1]["authors"]), kv[1]["plays"]), reverse=True)
    picked: list[str] = []
    for key, info in ranked:
        if len(info["authors"]) < 3:
            break
        flat = re.sub(r"[^a-z0-9]", "", key)
        if any(flat in re.sub(r"[^a-z0-9]", "", p) or re.sub(r"[^a-z0-9]", "", p) in flat for p in picked):
            continue  # "#nickeh30" and "nick eh 30" are one topic
        picked.append(key)
        if len(picked) >= top:
            break

    print(f"## Step 1: candidates from {len(queries)} broad searches of yesterday's TikTok videos")
    for key in picked:
        info = by_key[key]
        print(f"- {key}: {len(info['authors'])} different accounts in the sample, {info['plays']:,} plays")
    fast = []
    for sid, s in sounds.items():
        age = max((NOW - s["born"]) / 86400, 0.25)
        if age <= 21 and s["videos"] >= 500:
            fast.append((s["videos"] / age, age, sid, s))
    fast.sort(reverse=True)
    if fast:
        print("\nYoung sounds spreading fast (videos per day; a sound is a trend's carrier, find its topic):")
        for rate, age, sid, s in fast[:6]:
            print(f"- {rate:,.0f}/day ({s['videos']:,} videos, {age:.1f} days old): \"{s['title']}\" "
                  f":: https://www.tiktok.com/music/x-{sid} (example {s['url']})")
    print()
    return picked


def measure_tiktok(topic: str) -> dict:
    videos = tiktok(topic.lstrip("#"), "this-week")
    words = re.findall(r"[a-z0-9]+", topic.lower())
    flat = "".join(words)
    on_topic = [v for v in videos if flat in re.sub(r"[^a-z0-9]", "", (v["desc"] + " " + " ".join(v["tags"])).lower())]
    authors = {v["author"] for v in on_topic}
    big = {}
    for v in on_topic:
        if v["plays"] >= 100_000 and v["plays"] > big.get(v["author"], {}).get("plays", 0):
            big[v["author"]] = v
    fresh = [v for v in on_topic if NOW - v["when"] < 72 * 3600]
    first_big = min((v["when"] for v in big.values()), default=None)
    return {"accounts": len(authors), "big": len(big), "fresh": len(fresh),
            "plays": sum(v["plays"] for v in on_topic), "first_big": first_big,
            "examples": sorted(big.values(), key=lambda v: v["plays"], reverse=True)[:3]}


def novelty(topic: str) -> tuple[str, float]:
    """A new trend has no old videos: search all of TikTok's history for it.
    Huss, #inthistown and #nickeh30 had nothing older than 6 days; categories
    like #robloxstory or #newdance go back months."""
    videos = tiktok(topic.lstrip("#"), "all-time")
    oldest = max(((NOW - v["when"]) / 86400 for v in videos if v["when"]), default=0)
    return ("NEW" if oldest <= 21 else "OLDER TOPIC"), oldest


def measure_x(topic: str) -> str:
    data = call("/v1/twitter/search/posts", query=topic.lstrip("#"))
    handles, likes = set(), 0
    for post in data.get("posts") or []:
        user = ((post.get("core") or {}).get("user_results") or {}).get("result") or {}
        handle = (user.get("core") or {}).get("screen_name") or (user.get("legacy") or {}).get("screen_name")
        if handle:
            handles.add(handle)
            likes += (post.get("legacy") or {}).get("favorite_count") or 0
    return f"{len(handles)} different X accounts, {likes:,} likes in total (Google-indexed, lags hours)"


def coin(topic: str) -> str:
    term = topic.lstrip("#")
    try:
        pairs = [p for p in coincheck.search(term) if coincheck.matches(term, p) and not coincheck.fake(p)
                 and ((p.get("liquidity") or {}).get("usd") or 0) >= coincheck.MIN_LIQUIDITY]
    except Exception as err:
        return f"(coin check failed: {err})"
    # Skip pools whose market cap is absurd next to their liquidity (placeholders).
    pairs = [p for p in pairs if (p.get("marketCap") or p.get("fdv") or 0)
             <= 200 * ((p.get("liquidity") or {}).get("usd") or 0)]
    if not pairs:
        return "no coin with real liquidity"
    p = max(pairs, key=lambda p: (p.get("volume") or {}).get("h24") or 0)  # the one people actually trade
    return coincheck.line(p).lstrip("- ")


def verdict(m: dict) -> str:
    if m["big"] >= 8 and m["fresh"] >= 3:
        return "ORGANIC SPREAD"
    if m["big"] >= 4 or m["accounts"] >= 15:
        return "BUILDING"
    return "THIN"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topics", help="comma-separated topics to confirm (skips discovery)")
    ap.add_argument("--also", help="extra comma-separated discovery searches (big events going on now)")
    ap.add_argument("--confirm", type=int, default=10, help="how many candidates to confirm")
    ap.add_argument("--x", type=int, default=5, help="how many of the strongest to also check on X")
    args = ap.parse_args()

    if args.topics:
        topics = [t.strip() for t in args.topics.split(",") if t.strip()]
    else:
        queries = DISCOVERY + [q.strip() for q in (args.also or "").split(",") if q.strip()]
        topics = discover(queries, args.confirm)

    results = []
    for t in topics:
        try:
            m = measure_tiktok(t)
        except Exception as err:
            print(f"(TikTok check for '{t}' failed: {err})")
            continue
        results.append((t, m))
    for t, m in results:
        m["novelty"], m["oldest"] = ("", 0)
        if verdict(m) != "THIN":
            try:
                m["novelty"], m["oldest"] = novelty(t)
            except Exception as err:
                print(f"(novelty check for '{t}' failed: {err})")
    # New trends first, then by how many big accounts carry them.
    results.sort(key=lambda r: (r[1]["novelty"] == "NEW", r[1]["big"], r[1]["plays"]), reverse=True)

    print("## Step 2: how far each topic has spread (TikTok, past 7 days)")
    print("Big account = a different account whose video on it passed 100k plays. "
          "Many big accounts + fresh posts = organic spread. One big post is never a trend.\n")
    for i, (t, m) in enumerate(results):
        first = (f"first big video {(NOW - m['first_big']) / 86400:.1f} days ago" if m["first_big"]
                 else "no big video yet")
        tag = {"NEW": f", NEW (nothing older than {m['oldest']:.0f} days on TikTok)",
               "OLDER TOPIC": f", OLDER TOPIC (videos going back {m['oldest']:.0f} days: a category "
                              f"or a resurfacing; check what is new about it)"}.get(m["novelty"], "")
        print(f"### {t}: {verdict(m)}{tag}")
        print(f"  TikTok: {m['big']} big accounts, {m['accounts']} accounts in all, {m['plays']:,} plays, "
              f"{m['fresh']} videos in the last 72h, {first}")
        for v in m["examples"]:
            print(f"    - {v['plays']:,} plays, @{v['author']}: {v['desc'][:90]} :: {v['url']}")
        if i < args.x and verdict(m) != "THIN" and m["novelty"] == "NEW":
            try:
                print(f"  X: {measure_x(t)}")
            except Exception as err:
                print(f"  X: (check failed: {err})")
        print(f"  Coin: {coin(t)}")
        print()


if __name__ == "__main__":
    main()
