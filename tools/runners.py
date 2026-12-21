#!/usr/bin/env python3
"""Fresh runners: coins under 72 hours old that already have real trading.

This is the fastest signal Meme Radar has. When a meme starts to catch on,
someone mints a coin within hours, and the coin starts trading before any
tracker, explainer page or news site writes about the meme. Frutiger Aero
Yams had a coin pumping 5 to 6 days before the scans listed it. This list
would have shown it on day one.

Each line is a lead, not a find. The scan's job is to work out what meme or
event is behind each name, and whether it is still early.

Usage:
    python3 tools/runners.py              # Solana, BNB Chain and Base, coins under 72h
    python3 tools/runners.py --hours 24   # only coins under 24h

Several pools with the same name are grouped. Two or more sizeable pools for
one name is a PvP situation (competing coins for the same meme), and both
are linked.

Only uses the Python standard library.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xpost  # noqa: E402  (reads the X post each coin links to)
import safety  # noqa: E402  (launchpad / locked-liquidity / honeypot check)

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
NOW = dt.datetime.now(dt.timezone.utc)
MIN_VOLUME = 50_000      # 24h trading volume in dollars, to skip dust
PVP_SHARE = 0.25         # a second coin this big relative to the leader counts as a rival
# Second waves: a coin older than 72h that more than doubles in a day on real
# volume. Pan Baobao's 9-day-old coin went about 5x on 26-27 Nov 2026 while
# the scans only looked at coins under 72h.
REVIVAL_MAX_DAYS = 30
REVIVAL_MIN_CHANGE = 100   # percent in 24h
REVIVAL_MIN_VOLUME = 100_000
STABLE_QUOTES = {"SOL", "USDC", "USDT", "WETH", "ETH", "WSOL", "WBNB", "BNB", "USD1", "BUSD"}

# (network, durations, pages). GeckoTerminal allows about 30 calls a minute.
# BNB Chain is where Chinese-language memes get minted (Niu Lai 牛来 reached
# tens of millions there in Aug 2026), so it gets as much depth as we can afford.
PLAN = [("solana", ("1h", "6h", "24h"), 5), ("bsc", ("1h", "6h", "24h"), 3), ("base", ("6h", "24h"), 2)]
# --quick (hourly checks): only what moved in the last hour or six, about 1 minute.
QUICK_PLAN = [("solana", ("1h", "6h"), 2), ("bsc", ("1h", "6h"), 2), ("base", ("1h",), 1)]


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.load(resp)


def num(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def collect(max_hours: float) -> dict[str, dict]:
    pools: dict[str, dict] = {}
    for network, durations, pages in (QUICK_PLAN if "--quick" in sys.argv else PLAN):
        for duration in durations:
            for page in range(1, pages + 1):
                url = (f"https://api.geckoterminal.com/api/v2/networks/{network}/trending_pools"
                       f"?duration={duration}&page={page}")
                data = None
                for attempt in range(3):
                    time.sleep(2.2 if attempt == 0 else 15)
                    try:
                        data = get(url)
                        break
                    except Exception:
                        continue
                if not data:
                    continue
                for pool in data.get("data", []):
                    a = pool["attributes"]
                    created = dt.datetime.fromisoformat(a["pool_created_at"].replace("Z", "+00:00"))
                    hours = (NOW - created).total_seconds() / 3600
                    volume = num(a.get("volume_usd", {}).get("h24"))
                    if hours > max(max_hours, REVIVAL_MAX_DAYS * 24) or volume < MIN_VOLUME:
                        continue
                    base = pool.get("relationships", {}).get("base_token", {}).get("data", {}).get("id", "")
                    pools[a["address"]] = {
                        "network": network,
                        "token": base.split("_", 1)[-1],
                        "address": a["address"],
                        "name": a["name"].split(" / ")[0].strip(),
                        "quote": a["name"].split(" / ")[-1].strip(),
                        "hours": hours,
                        "mcap": num(a.get("market_cap_usd")) or num(a.get("fdv_usd")),
                        "volume": volume,
                        "reserve": num(a.get("reserve_in_usd")),
                        "change": num(a.get("price_change_percentage", {}).get("h24")),
                    }
    return pools


def token_ages(pools: dict[str, dict]) -> None:
    """A new pool can belong to an old coin. Ask DexScreener when each token's
    first pool was created, and keep that as the coin's real age."""
    by_chain: dict[str, set[str]] = {}
    for p in pools.values():
        if p["token"]:
            by_chain.setdefault(p["network"], set()).add(p["token"])
    first: dict[str, float] = {}
    links: dict[str, list[str]] = {}
    for chain, tokens in by_chain.items():
        tokens = sorted(tokens)
        for i in range(0, len(tokens), 30):
            try:
                pairs = get(f"https://api.dexscreener.com/tokens/v1/{chain}/{','.join(tokens[i:i + 30])}")
            except Exception:
                continue
            for pair in pairs if isinstance(pairs, list) else []:
                created = pair.get("pairCreatedAt")
                addr = pair.get("baseToken", {}).get("address", "")
                if created and addr:
                    first[addr] = min(first.get(addr, created), created)
                info = pair.get("info") or {}
                for item in (info.get("socials") or []) + (info.get("websites") or []):
                    url = item.get("url", "")
                    if url and url not in links.setdefault(addr, []):
                        links[addr].append(url)
            time.sleep(0.5)
    for p in pools.values():
        p["links"] = links.get(p["token"], [])
        created = first.get(p["token"])
        if created:
            p["hours"] = max(p["hours"], (NOW.timestamp() * 1000 - created) / 3_600_000)


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9぀-ヿ一-鿿]", "", name.lower().lstrip("$"))


def main() -> None:
    hours = 72.0
    if "--hours" in sys.argv:
        hours = float(sys.argv[sys.argv.index("--hours") + 1])
    pools = collect(hours)
    token_ages(pools)
    revivals = {k: p for k, p in pools.items() if hours < p["hours"] <= REVIVAL_MAX_DAYS * 24
                and p["change"] >= REVIVAL_MIN_CHANGE and p["volume"] >= REVIVAL_MIN_VOLUME}
    pools = {k: p for k, p in pools.items() if p["hours"] <= hours}
    groups: dict[str, list[dict]] = {}
    for p in pools.values():
        if p["name"].upper() in STABLE_QUOTES:
            continue
        groups.setdefault(key(p["name"]), []).append(p)
    ranked = sorted(groups.values(), key=lambda g: max(x["volume"] for x in g), reverse=True)
    print("Each coin line ends with a safety check. Only SAFE coins (approved launchpad or locked liquidity, "
          "no honeypot signs) may go into an item's coin.tokens; an UNSAFE coin can still point to a meme.")
    print(f"Fresh runners: {len(ranked)} coin names under {hours:.0f}h old with over ${MIN_VOLUME:,} traded in 24h "
          f"(newest first within each name). Find the meme behind each one.")
    for group in ranked:
        group.sort(key=lambda x: x["mcap"], reverse=True)
        leader = group[0]
        rivals = [x for x in group[1:] if x["mcap"] >= PVP_SHARE * leader["mcap"] and x["mcap"] >= 20_000]
        tag = " [PvP: competing coins]" if rivals else ""
        if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f]", leader["name"]):
            tag += " [ASIAN-SCRIPT NAME: translate it; often a viral story days before the West sees it]"
        youngest = min(x["hours"] for x in group)
        print(f"- {leader['name']}{tag}: youngest coin {youngest:.0f}h old")
        for p in [leader] + rivals[:2]:
            _, why = safety.assess(p["network"], p["token"], p["address"], p.get("reserve"), p["mcap"])
            print(f"    {p['name']} on {p['network']} (paired with {p['quote']}): mcap ${p['mcap']:,.0f}, "
                  f"24h volume ${p['volume']:,.0f}, {p['change']:+.0f}% 24h, coin {p['hours']:.0f}h old"
                  f" :: https://dexscreener.com/{p['network']}/{p['address']}")
            print(f"      [{why}]")
        # What the coin's creators say it is about: the X posts they linked.
        group_links: list[str] = []
        for p in group:  # rivals and copies often link the source post when the leader does not
            group_links += [u for u in p.get("links", []) if u not in group_links]
        posts = [u for u in group_links if xpost.STATUS.search(u)][:2]
        others = [u for u in group_links if not xpost.STATUS.search(u)][:3]
        if posts:
            print("    source posts on X:")
            for row in xpost.report(posts):
                print("      " + row)
        if others:
            print("    other links: " + " | ".join(others))
        if not posts and not others:
            print("    no links attached: search the name on X via WebSearch (site:x.com)")

    print(f"\n## Second waves: coins {hours / 24:.0f} to {REVIVAL_MAX_DAYS} days old that rose over "
          f"{REVIVAL_MIN_CHANGE}% in 24h with over ${REVIVAL_MIN_VOLUME:,} traded")
    print("An older coin waking up usually means NEW news on an old story (Pan Baobao, 26 Nov). "
          "Find what happened today, and check whether the story was listed before.")
    best: dict[str, dict] = {}
    for p in revivals.values():
        k = key(p["name"])
        if k not in best or p["volume"] > best[k]["volume"]:
            best[k] = p
    for p in sorted(best.values(), key=lambda x: x["change"], reverse=True):
        p["why"] = safety.assess(p["network"], p["token"], p["address"], p.get("reserve"), p["mcap"])[1]
        tag = " [ASIAN-SCRIPT NAME]" if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f]", p["name"]) else ""
        print(f"- {p['name']}{tag} on {p['network']}: {p['change']:+.0f}% 24h, mcap ${p['mcap']:,.0f}, "
              f"24h volume ${p['volume']:,.0f}, coin {p['hours'] / 24:.0f} days old"
              f" :: https://dexscreener.com/{p['network']}/{p['address']}  [{p['why']}]")
    if not best:
        print("(none right now)")


if __name__ == "__main__":
    main()
