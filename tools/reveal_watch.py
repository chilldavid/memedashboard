#!/usr/bin/env python3
"""Minute-by-minute watch for the Khao Kheow baby hippo reveal (19 Nov 2026).

Loops until something happens or the deadline passes, then prints one line
and exits, so whoever started it is woken immediately:

  REVEAL <time> <url> :: <text>   the zoo posted about the sex, a vote or a name
  COIN <name> <mcap> <url>        a new coin with a hippo-related name started trading
  DEADLINE                        nothing happened before --until

Every minute (free):  newest Solana pools on GeckoTerminal, for hippo-related names.
Every --fb-every minutes (1 ScrapeCreators credit each): the zoo's Facebook posts.

Usage:
    python3 tools/reveal_watch.py --until 2026-11-19T12:00 --fb-every 2 --seen-file state.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/126.0"
ZOO = "https://www.facebook.com/kkopenzoo"
# Thai words: sex, little boy, little girl, male, female, name, vote, naming, the tiny one
POST_WORDS = ["เพศ", "หนุ่มน้อย", "สาวน้อย", "ตัวผู้", "ตัวเมีย", "ชื่อ", "โหวต", "ตั้งชื่อ", "เจ้าจิ๋ว", "ลูกหมูตุ๋น"]
COIN_WORDS = ["hippo", "jiw", "manao", "manow", "moodeng", "moo deng", "mootun", "moo tun", "pygmy", "lemonpig",
              "lemon pig", "ฮิปโป", "หมู", "จิ๋ว"]
BKK = dt.timezone(dt.timedelta(hours=7))


def get(url: str, headers: dict | None = None, timeout: int = 60):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def check_facebook(since: float, seen: set[str]) -> str | None:
    data = get("https://api.scrapecreators.com/v1/facebook/profile/posts?url=" + ZOO,
               headers={"x-api-key": "proxy-injected"})
    for post in data.get("posts") or []:
        when = post.get("publishTime") or 0
        url = post.get("url") or ""
        text = " ".join((post.get("text") or "").split())
        if when < since or url in seen:
            continue
        seen.add(url)
        # Teasers ("tomorrow!", "boy or girl?", "get ready", "guess") are not the reveal.
        teaser = any(t in text for t in ("พรุ่งนี้", "หรือสาวน้อย", "หรือหนุ่มน้อย", "ทายกัน", "เตรียมเฉลย",
                                         "เตรียมลุ้น", "จะเป็นหนุ่มน้อย", "จะเป็นสาวน้อย"))
        if any(w in text for w in POST_WORDS) and not teaser and "19 พ" not in text[:40]:
            stamp = dt.datetime.fromtimestamp(when, BKK).strftime("%H:%M Bangkok")
            return f"REVEAL {stamp} {url} :: {text[:400]}"
    return None


def check_coins(seen: set[str]) -> str | None:
    data = get("https://api.geckoterminal.com/api/v2/networks/solana/new_pools?page=1", timeout=30)
    for pool in data.get("data", []):
        a = pool["attributes"]
        name = a["name"].split(" / ")[0]
        low = name.lower()
        if pool["id"] in seen or not any(w in low for w in COIN_WORDS):
            continue
        seen.add(pool["id"])
        vol = float((a.get("volume_usd") or {}).get("m5") or 0) + float((a.get("volume_usd") or {}).get("h1") or 0)
        if vol >= 5_000:
            return (f"COIN {name} mcap ${float(a.get('fdv_usd') or 0):,.0f} volume ${vol:,.0f} "
                    f":: https://dexscreener.com/solana/{a['address']}")
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", required=True, help="Bangkok local time, e.g. 2026-11-19T18:00")
    ap.add_argument("--fb-every", type=int, default=2, help="minutes between Facebook checks")
    ap.add_argument("--since", default="2026-11-18T00:00", help="ignore zoo posts before this Bangkok time")
    ap.add_argument("--seen-file", default="reveal_seen.json")
    args = ap.parse_args()
    until = dt.datetime.fromisoformat(args.until).replace(tzinfo=BKK)
    since = dt.datetime.fromisoformat(args.since).replace(tzinfo=BKK).timestamp()
    path = Path(args.seen_file)
    seen = set(json.loads(path.read_text())) if path.exists() else set()
    minute = 0
    while dt.datetime.now(BKK) < until:
        found = None
        try:
            found = check_coins(seen)
        except Exception as err:
            print(f"(coin check failed: {err})", file=sys.stderr)
        if not found and minute % args.fb_every == 0:
            try:
                found = check_facebook(since, seen)
            except Exception as err:
                print(f"(facebook check failed: {err})", file=sys.stderr)
        path.write_text(json.dumps(sorted(seen)))
        if found:
            print(found, flush=True)
            return
        minute += 1
        time.sleep(60)
    print("DEADLINE", flush=True)


if __name__ == "__main__":
    main()
