#!/usr/bin/env python3
"""What crypto Twitter and AI Twitter are shouting about right now.

Built after CIRG (29 Nov 2026): 21 top cryptographers launched the
"Cryptography Incident Review Group" amid rumours that AI labs had broken
parts of cryptography. Big crypto accounts (@cryptorover, @crypto_banter,
@cryptopunk7213, @kimmonismus) posted it between 11:57 and 13:23 UTC, $CIRG
was minted many times within the hour, and the scans missed it: news sites
had not written it up yet, and the crypto-news feed only reads news sites.

This tool reads the latest posts of a fixed list of fast "breaking news"
accounts on X (crypto, AI and markets), keeps the last 12 hours, and prints:
  1. names, acronyms and phrases that SEVERAL of these accounts mention
     (a new group, product, model, nickname or slogan is the ticker), and
  2. their most-liked recent posts.

Costs 1 ScrapeCreators credit per account (default 10). The key is injected
by the network proxy; this file only sends a placeholder header.

Usage:
    python3 tools/ctnews.py
    python3 tools/ctnews.py --hours 6 --accounts "WatcherGuru,cryptorover"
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

SC = "https://api.scrapecreators.com/v1/twitter/user-tweets"
KEY = {"x-api-key": "proxy-injected"}
# Only accounts for which ScrapeCreators returns the LATEST posts (tested 29 Nov
# 2026). For many big accounts it returns about 100 old "popular" posts
# instead (cryptopunk7213, kimmonismus, zerohedge, PopBase, ...), which is useless here.
ACCOUNTS = [
    "cryptorover", "crypto_banter", "MarioNawfal", "WatcherGuru",   # crypto Twitter's loudest breaking-news voices
    "BitcoinMagazine", "CoinDesk", "WuBlockchain",                  # crypto news (WuBlockchain: China and Asia)
    "Polymarket", "KobeissiLetter", "testingcatalog",               # what bettors, markets and AI watchers talk about
]
COMMON = {
    "BTC", "ETH", "SOL", "XRP", "BNB", "USD", "USDT", "USDC", "ETF", "ETFS", "SEC", "CEO", "USA", "FED", "NFT", "API",
    "AI", "AGI", "GDP", "CPI", "FOMC", "IPO", "DOGE", "ATH", "NOW", "THE", "AND", "FOR", "NEW", "JUST", "THIS",
    "BREAKING", "HUGE", "WATCH", "ALERT", "NEWS", "LIVE", "UPDATE", "BULLISH", "BEARISH", "UK", "EU", "UN", "US",
    "NYSE", "NASDAQ", "SPX", "QQQ", "WHAT", "WHY", "HOW", "ITS", "YOU", "ARE", "NOT", "ALL", "OUT", "HAS", "WILL",
    "OPENAI", "GPT", "LLM", "CRYPTO", "BITCOIN", "MILLION", "BILLION", "TRILLION", "PER", "VIA", "RT", "AM", "PM",
}
NOW = dt.datetime.now(dt.timezone.utc)


def fetch(handle: str) -> tuple[str, list[dict], str | None]:
    url = SC + "?" + urllib.parse.urlencode({"handle": handle})
    req = urllib.request.Request(url, headers={"User-Agent": "meme-radar", **KEY})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.load(resp)
    except Exception as err:
        return handle, [], str(err)
    posts = []
    for t in data.get("tweets") or []:
        legacy = t.get("legacy") or {}
        try:
            when = dt.datetime.strptime(legacy.get("created_at", ""), "%a %b %d %H:%M:%S %z %Y")
        except ValueError:
            continue
        text = " ".join((legacy.get("full_text") or "").split())
        if text.startswith("RT @"):
            continue
        posts.append({
            "handle": handle, "when": when, "text": text,
            "likes": legacy.get("favorite_count") or 0,
            "views": int((t.get("views") or {}).get("count") or 0),
            "url": f"https://x.com/{handle}/status/{t.get('rest_id')}",
        })
    return handle, posts, None


def terms(text: str) -> set[str]:
    """Candidate tickers: ACRONYMS, $TICKERS, "Quoted Names" and Capitalised Multi Word Names."""
    found = set()
    clean = re.sub(r"https?://\S+", " ", text)
    for m in re.findall(r"\$([A-Za-z][A-Za-z0-9]{1,11})\b", clean):
        found.add(m.upper())
    for m in re.findall(r"\b([A-Z][A-Z0-9]{2,7})\b", clean):
        found.add(m)
    for m in re.findall(r"[\"“']([A-Z][^\"”']{2,40})[\"”']", clean):
        found.add(m.strip())
    for m in re.findall(r"\b((?:[A-Z][a-z]+ ){1,4}[A-Z][a-z]+)\b", clean):
        if len(m) > 6:
            found.add(m)
    return {f for f in found if f.upper() not in COMMON and not f.isdigit()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=12)
    ap.add_argument("--accounts", help="comma-separated handles (default: the built-in list)")
    args = ap.parse_args()
    handles = [h.strip().lstrip("@") for h in args.accounts.split(",")] if args.accounts else ACCOUNTS
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(fetch, handles))
    posts, failed = [], []
    for handle, items, err in results:
        if err:
            failed.append(f"{handle} ({err})")
        elif len(items) >= 90:  # "popular posts" mode, not the latest
            failed.append(f"{handle} (returned old popular posts, not the latest)")
            items = []
        posts += [p for p in items if (NOW - p["when"]).total_seconds() <= args.hours * 3600]

    by_term: dict[str, dict] = collections.defaultdict(lambda: {"accounts": set(), "likes": 0, "example": None})
    for p in posts:
        for t in terms(p["text"]):
            e = by_term[t]
            e["accounts"].add(p["handle"])
            e["likes"] += p["likes"]
            if not e["example"] or p["likes"] > e["example"]["likes"]:
                e["example"] = p
    shared = sorted(((t, e) for t, e in by_term.items() if len(e["accounts"]) >= 2),
                    key=lambda kv: (len(kv[1]["accounts"]), kv[1]["likes"]), reverse=True)

    print(f"## Crypto, AI and markets Twitter, last {args.hours:.0f}h ({len(posts)} posts from "
          f"{len(handles) - len(failed)} accounts)")
    print("Names, acronyms and phrases that several of these accounts mention. A NEW group, product, model, "
          "nickname or slogan here is a likely ticker (CIRG, 29 Nov): run coincheck.py on it.")
    for t, e in shared[:20]:
        ex = e["example"]
        print(f"- {t}: {len(e['accounts'])} accounts ({', '.join(sorted(e['accounts']))}), {e['likes']:,} likes "
              f":: {ex['text'][:140]} :: {ex['url']}")
    if not shared:
        print("(nothing mentioned by two or more accounts)")
    print("\n## Most-liked posts")
    for p in sorted(posts, key=lambda p: p["likes"], reverse=True)[:15]:
        age = (NOW - p["when"]).total_seconds() / 3600
        print(f"- {p['likes']:,} likes, {p['views']:,} views, {age:.0f}h ago, @{p['handle']}: {p['text'][:180]} :: {p['url']}")
    if failed:
        print("\n(failed: " + "; ".join(failed) + ")")


if __name__ == "__main__":
    main()
