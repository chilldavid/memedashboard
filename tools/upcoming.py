#!/usr/bin/env python3
"""Talk about things that are ABOUT to happen (reveals, launches, names).

Built after the CCTV Gala mascot (17 Dec 2026). China Media Group revealed
the 2027 Spring Festival Gala mascots (善绵绵 and two sister sheep) at about
10:00 UTC on 17 Dec; $善绵绵 on BNB went from $45k to $517k in 23 minutes,
and our first listing (13:00) was at $0.9M. The owner: "Surely someone
somewhere mentioned an upcoming gala event that will have a mascot, that
should have been picked up 1-2 days before." They did: from 13 Dec Chinese
crypto X pushed pre-launch "Gala mascot" coins (羊墩墩), on 15 Dec people
guessed the name, and on 17 Dec from 09:28 UTC at least 8 accounts posted
about "the hot expectation of the Year of the Goat Gala mascot". None of our
tools read Chinese crypto X or looked for things that are coming.

This tool searches X (Chinese, English, Japanese, Korean) for anticipation
words (mascot, reveal, unveil, "coming soon", "tomorrow", "countdown",
即将, 官宣, 揭晓, 预告, 発表, 공개 ...), keeps the last N hours, and lists:
  1. hashtags and names that several DIFFERENT accounts attach to that
     anticipation talk (the coming thing), and
  2. the most-liked anticipation posts.
A thing several accounts expect soon is a catalyst: add it to the calendar
with its likely names, coin-check them now, and check again on the day.

Costs about 1 ScrapeCreators credit per search (about 25 per run). The key
is injected by the network proxy; this file only sends a placeholder header.

Usage:
    python3 tools/upcoming.py [--hours 72] [--extra "phrase one,phrase two"]
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SC = "https://api.scrapecreators.com/v1/twitter/search/posts"
KEY = {"x-api-key": "proxy-injected"}
QUERIES = [
    # Chinese crypto X: what traders say is the next hot topic (found the Gala talk)
    "新热点", "中文 Meme 项目", "中文meme", "今晚 关注", "热点预期",
    # Chinese (crypto X talks about Chinese events first)
    "吉祥物", "即将发布", "即将官宣", "即将揭晓", "官宣倒计时", "明天发布", "热点预期", "预告 发布会", "首发 定档",
    # English
    "mascot reveal", "will be unveiled", "reveal tomorrow", "announcement tomorrow", "coming this week",
    "name reveal", "official mascot",
    # Japanese, Korean
    "マスコット 発表", "明日 発表", "공개 예정", "마스코트",
]
COMMON = {"btc", "bnb", "eth", "sol", "crypto", "meme", "memecoin", "airdrop", "web3", "ai", "nft", "币安", "比特币",
          "以太坊", "加密货币", "fyp", "breaking", "news", "binance", "solana", "ethereum", "bitcoin", "x", "the"}
NOW = dt.datetime.now(dt.timezone.utc)


def search(query: str) -> list[dict]:
    url = SC + "?" + urllib.parse.urlencode({"query": query})
    req = urllib.request.Request(url, headers={"User-Agent": "meme-radar", **KEY})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.load(resp)
            break
        except Exception:
            if attempt:
                return []
    out = []
    for t in data.get("posts") or data.get("tweets") or []:
        legacy = t.get("legacy") or t
        try:
            when = dt.datetime.strptime(legacy.get("created_at", ""), "%a %b %d %H:%M:%S %z %Y")
        except ValueError:
            continue
        url = t.get("url") or ""
        m = re.search(r"x\.com/([^/]+)/status", url)
        out.append({"when": when, "author": (m.group(1) if m else "?").lower(), "url": url,
                    "text": " ".join((legacy.get("full_text") or "").split()),
                    "likes": legacy.get("favorite_count") or 0, "query": query})
    return out


def topics(text: str) -> set[str]:
    """Hashtags, $tickers, quoted names and 「」/“” names: what the post expects."""
    found = set()
    clean = re.sub(r"https?://\S+", " ", text)
    for m in re.findall(r"#([^\s#.,!?，。！？]{2,20})", clean):
        found.add(m)
    for m in re.findall(r"\$([A-Za-z\u4e00-\u9fff][\w\u4e00-\u9fff]{1,11})", clean):
        found.add(m)
    for m in re.findall(r"[「『“\"]([^」』”\"]{2,16})[」』”\"]", clean):
        found.add(m.strip())
    return {f for f in found if f.lower() not in COMMON and not f.isdigit()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=72)
    ap.add_argument("--extra", help="comma-separated extra searches")
    args = ap.parse_args()
    queries = QUERIES + ([q.strip() for q in args.extra.split(",") if q.strip()] if args.extra else [])
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(search, queries))

    posts = {}
    for items in results:
        for p in items:
            if (NOW - p["when"]).total_seconds() <= args.hours * 3600:
                posts[p["url"]] = p
    by: dict[str, dict] = collections.defaultdict(lambda: {"authors": set(), "likes": 0, "top": None, "first": None})
    for p in posts.values():
        for t in topics(p["text"]):
            e = by[t]
            e["authors"].add(p["author"])
            e["likes"] += p["likes"]
            if not e["top"] or p["likes"] > e["top"]["likes"]:
                e["top"] = p
            if not e["first"] or p["when"] < e["first"]["when"]:
                e["first"] = p
    rows = sorted(((t, e) for t, e in by.items() if len(e["authors"]) >= 2),
                  key=lambda kv: (len(kv[1]["authors"]), kv[1]["likes"]), reverse=True)

    print(f"## Coming soon on X, last {args.hours:.0f}h ({len(posts)} posts from {len(queries)} searches)")
    print("Things several DIFFERENT accounts expect soon (a reveal, a mascot, a name, a launch). One that ordinary "
          "people will care about is a catalyst (CCTV Gala mascot, 17 Dec): find out what and when, coin-check the "
          "likely names now, put it in the catalyst calendar, and check it on the day.")
    for t, e in rows[:20]:
        top, first = e["top"], e["first"]
        age = (NOW - first["when"]).total_seconds() / 3600
        print(f"- {t}: {len(e['authors'])} accounts, {e['likes']:,} likes, first {age:.0f}h ago :: "
              f"{top['text'][:140]} :: {top['url']}")
    if not rows:
        print("(nothing several accounts expect)")
    print("\n## Most-liked anticipation posts")
    for p in sorted(posts.values(), key=lambda p: p["likes"], reverse=True)[:12]:
        age = (NOW - p["when"]).total_seconds() / 3600
        print(f"- {p['likes']:,} likes, {age:.0f}h ago, @{p['author']} [{p['query']}]: {p['text'][:160]} :: {p['url']}")


if __name__ == "__main__":
    main()
