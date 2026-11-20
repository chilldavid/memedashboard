#!/usr/bin/env python3
"""Minute-by-minute watch for an animal's name reveal on a zoo's own accounts.

Built for the Cincinnati Zoo giraffe calf (name due 25 Nov 2026), but any zoo
works. Loops until something happens or the deadline passes, then prints one
line and exits, so whoever started it is woken immediately:

  POST <source> <time UTC> <url> :: <text>   a new zoo post mentions the animal
  COIN <name> <mcap> <volume> <url>          a new coin with a matching name trades
  DEADLINE                                   nothing happened before --until

Every minute (free): newest Solana pools on GeckoTerminal, for matching names.
Every minute (1 ScrapeCreators credit): the zoo's Facebook and Instagram, taking
turns, so each is read every 2 minutes.

Any new post that mentions the animal is reported, not only the name itself:
a "name reveal at noon" teaser is worth knowing too. Restart with the same
--seen-file to skip what was already reported.

Usage:
    python3 tools/name_watch.py --until 2026-11-25T21:00 --tz -5 \
        --facebook cincinnatizoo --instagram cincinnatizoo \
        --post-words giraffe,calf,tessa --coin-words giraffe,tessa,raffe \
        --seen-file state.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/126.0"
SC = "https://api.scrapecreators.com"
KEY = {"x-api-key": "proxy-injected"}  # the network proxy swaps in the real key


def get(url: str, headers: dict | None = None, timeout: int = 60):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def facebook_posts(page: str):
    data = get(f"{SC}/v1/facebook/profile/posts?url=https://www.facebook.com/{page}", KEY)
    for p in data.get("posts") or []:
        yield "facebook", p.get("publishTime") or 0, p.get("url") or "", p.get("text") or ""


def instagram_posts(handle: str):
    data = get(f"{SC}/v2/instagram/user/posts?handle={handle}", KEY)
    for p in data.get("items") or []:
        cap = p.get("caption") or {}
        text = cap.get("text") if isinstance(cap, dict) else str(cap)
        yield "instagram", p.get("taken_at") or 0, f"https://www.instagram.com/p/{p.get('code')}/", text or ""


def check_posts(posts, since: float, words: list[str], seen: set[str]) -> str | None:
    for source, when, url, text in posts:
        text = " ".join(text.split())
        if when < since or not url or url in seen:
            continue
        seen.add(url)
        if any(w in text.lower() for w in words):
            stamp = dt.datetime.fromtimestamp(when, dt.timezone.utc).strftime("%H:%M UTC")
            return f"POST {source} {stamp} {url} :: {text[:500]}"
    return None


def check_coins(words: list[str], seen: set[str]) -> str | None:
    data = get("https://api.geckoterminal.com/api/v2/networks/solana/new_pools?page=1", timeout=30)
    for pool in data.get("data", []):
        a = pool["attributes"]
        name = a["name"].split(" / ")[0]
        if pool["id"] in seen or not any(w in name.lower() for w in words):
            continue
        seen.add(pool["id"])
        vol = float((a.get("volume_usd") or {}).get("h1") or 0)
        if vol >= 5_000:
            return (f"COIN {name} mcap ${float(a.get('fdv_usd') or 0):,.0f} volume ${vol:,.0f} "
                    f":: https://dexscreener.com/solana/{a['address']}")
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", required=True, help="local time at the zoo, e.g. 2026-11-25T21:00")
    ap.add_argument("--tz", type=float, default=-5, help="zoo's UTC offset in hours (Cincinnati in Nov: -5)")
    ap.add_argument("--since", help="ignore posts before this zoo-local time (default: now)")
    ap.add_argument("--facebook", help="Facebook page name")
    ap.add_argument("--instagram", help="Instagram handle")
    ap.add_argument("--post-words", required=True, help="comma-separated, lower case")
    ap.add_argument("--coin-words", required=True, help="comma-separated, lower case")
    ap.add_argument("--seen-file", default="name_seen.json")
    args = ap.parse_args()

    zone = dt.timezone(dt.timedelta(hours=args.tz))
    until = dt.datetime.fromisoformat(args.until).replace(tzinfo=zone)
    since = (dt.datetime.fromisoformat(args.since).replace(tzinfo=zone).timestamp()
             if args.since else time.time())
    post_words = [w.strip() for w in args.post_words.split(",") if w.strip()]
    coin_words = [w.strip() for w in args.coin_words.split(",") if w.strip()]
    sources = [s for s in ((facebook_posts, args.facebook), (instagram_posts, args.instagram)) if s[1]]

    path = Path(args.seen_file)
    seen = set(json.loads(path.read_text())) if path.exists() else set()
    minute = 0
    while dt.datetime.now(zone) < until:
        found = None
        try:
            found = check_coins(coin_words, seen)
        except Exception as err:
            print(f"(coin check failed: {err})", file=sys.stderr)
        if not found and sources:
            fetch, account = sources[minute % len(sources)]
            try:
                found = check_posts(fetch(account), since, post_words, seen)
            except Exception as err:
                print(f"({fetch.__name__} failed: {err})", file=sys.stderr)
        path.write_text(json.dumps(sorted(seen)))
        if found:
            print(found, flush=True)
            return
        minute += 1
        time.sleep(60)
    print("DEADLINE", flush=True)


if __name__ == "__main__":
    main()
