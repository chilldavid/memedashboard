#!/usr/bin/env python3
"""Check whether a meme already has a coin, and how big and how old it is.

Usage:
    python3 tools/coincheck.py "chill guy" "moo deng" PNUT

For each search term it asks DexScreener for matching tokens and prints the
largest ones by liquidity. It also prints a one-line verdict:

    none     nothing trading with real liquidity   -> nobody has tokenized it yet
    micro    largest coin under $250k market cap   -> coins exist but it is very early
    exists   largest coin $250k to $20M            -> a clear leader is already trading
    crowded  largest coin over $20M                -> the trade is well known

Many tokens share a name with something famous and are scams or dead. Treat
this as "is there a market yet", not as "this is the coin to buy".

Every coin is run through tools/safety.py: only coins launched on an approved
launchpad (pump.fun, stonk.fun, four.meme, Flap, Long, Pons) or with locked
liquidity, and with no honeypot signs, count for the verdict and go into
coin.tokens. The others are listed under "UNSAFE, never list as the coin".

Only uses the Python standard library.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safety  # noqa: E402  (launchpad / locked-liquidity / honeypot check)

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
MIN_LIQUIDITY = 5_000  # ignore dust pools below this many dollars


def search(term: str) -> list[dict]:
    url = "https://api.dexscreener.com/latest/dex/search?q=" + urllib.parse.quote(term)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.load(resp).get("pairs") or []


def age(ms: int | None) -> str:
    if not ms:
        return "age unknown"
    delta = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc)
    if delta.days >= 60:
        return f"{delta.days // 30} months old"
    if delta.days >= 1:
        return f"{delta.days} days old"
    return f"{int(delta.total_seconds() // 3600)} hours old"


def verdict(top_mcap: float) -> str:
    if top_mcap <= 0:
        return "none"
    if top_mcap < 250_000:
        return "micro"
    if top_mcap < 20_000_000:
        return "exists"
    return "crowded"


def matches(term: str, pair: dict) -> bool:
    """True when every word of the search term appears in the token's name or symbol.

    DexScreener search is loose ("frutiger aero" returns Aerodrome), so only
    real name matches count towards the verdict.
    """
    token = pair["baseToken"]
    raw = (token.get("name", "") + token.get("symbol", "")).lower()
    # Chinese, Japanese, Korean and Thai names: match the characters themselves
    # (before 30 Nov 2026 a name like 哦鲸鲸 never counted as a match).
    asian = re.findall(r"[\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+", term)
    if asian and not all(a in raw for a in asian):
        return False
    hay = re.sub(r"[^a-z0-9]", "", raw)
    words = re.findall(r"[a-z0-9]+", term.lower())
    return bool(words or asian) and all(w in hay for w in words)


def fake(p: dict) -> bool:
    """Pools that show a big market cap but nobody trades, or where the 'liquidity'
    equals the whole market cap, are usually placeholders or scams. Skip them."""
    if len(p["baseToken"].get("name", "")) > 60:  # keyword-stuffed names match every search
        return True
    mcap = p.get("marketCap") or p.get("fdv") or 0
    liq = (p.get("liquidity") or {}).get("usd") or 0
    vol = (p.get("volume") or {}).get("h24") or 0
    if mcap >= 100_000 and vol < 1_000:
        return True
    return mcap >= 1_000_000 and liq >= 0.9 * mcap


def line(p: dict) -> str:
    mcap = p.get("marketCap") or p.get("fdv") or 0
    liq = (p.get("liquidity") or {}).get("usd") or 0
    vol = (p.get("volume") or {}).get("h24") or 0
    chg = (p.get("priceChange") or {}).get("h24")
    chg_txt = f"{chg:+.0f}% 24h" if isinstance(chg, (int, float)) else "n/a"
    return (f"- {p['baseToken']['name'][:40]} (${p['baseToken']['symbol'][:16]}) on {p['chainId']}: "
            f"mcap ${mcap:,.0f}, liquidity ${liq:,.0f}, 24h volume ${vol:,.0f}, {chg_txt}, "
            f"{age(p.get('pairCreatedAt'))} :: {p.get('url')}")


def check(term: str) -> None:
    try:
        pairs = search(term)
    except Exception as err:
        print(f"## {term}\n(lookup failed: {err})\n")
        return
    # Keep the deepest pool per token, and drop dust.
    best: dict[str, dict] = {}
    for p in pairs:
        liq = (p.get("liquidity") or {}).get("usd") or 0
        if liq < MIN_LIQUIDITY:
            continue
        key = p["chainId"] + ":" + p["baseToken"]["address"]
        if key not in best or liq > ((best[key].get("liquidity") or {}).get("usd") or 0):
            best[key] = p
    ranked = sorted(best.values(), key=lambda p: p.get("marketCap") or p.get("fdv") or 0, reverse=True)
    candidates = [p for p in ranked if matches(term, p) and not fake(p)][:8]
    exact, unsafe = [], []
    for p in candidates:
        ok, why = safety.assess(p["chainId"], p["baseToken"]["address"], p.get("pairAddress"),
                                (p.get("liquidity") or {}).get("usd") or 0, p.get("marketCap") or p.get("fdv") or 0)
        p["_safety"] = why
        (exact if ok else unsafe).append(p)
    loose = [p for p in ranked if not matches(term, p)]
    top_mcap = (exact[0].get("marketCap") or exact[0].get("fdv") or 0) if exact else 0
    print(f"## {term}")
    print(f"verdict: {verdict(top_mcap)}  ({len(exact)} name-matching tokens with more than ${MIN_LIQUIDITY:,} liquidity)")
    for p in exact[:5]:
        print(line(p) + "  [" + p["_safety"] + "]")
    if unsafe:
        print(f"  UNSAFE, never list as the coin ({len(unsafe)}):")
        for p in unsafe[:4]:
            print("  " + line(p) + "  [" + p["_safety"] + "]")
    if exact:
        # Main runner(s): the leader, plus any rival at least a quarter of its size (a PvP).
        lead_mcap = top_mcap or 1
        main = [exact[0]] + [p for p in exact[1:4]
                             if (p.get("marketCap") or p.get("fdv") or 0) >= 0.25 * lead_mcap
                             and (p.get("marketCap") or p.get("fdv") or 0) >= 20_000][:1]
        tokens = [{
            "symbol": "$" + p["baseToken"]["symbol"].lstrip("$")[:16],
            "chain": p["chainId"],
            "mcap": round(p.get("marketCap") or p.get("fdv") or 0),
            "created": dt.datetime.fromtimestamp(p["pairCreatedAt"] / 1000, dt.timezone.utc).strftime("%Y-%m-%d")
            if p.get("pairCreatedAt") else None,
            "url": p.get("url"),
        } for p in main]
        print("PvP: two competing main coins." if len(tokens) > 1 else "One main coin.")
        print("coin.tokens = " + json.dumps(tokens, ensure_ascii=False))
        created = exact[0].get("pairCreatedAt")
        if created:
            days = (dt.datetime.now(dt.timezone.utc).timestamp() * 1000 - created) / 86_400_000
            flag = ("LATE: the main coin has traded for more than 3 days" if days > 3 and top_mcap >= 25_000
                    else "only a tiny coin, not late" if days > 3 else "still fresh")
            print(f"main coin created {days:.1f} days ago ({flag})")
    if loose:
        print(f"  loosely related, not counted ({len(loose)}):")
        for p in loose[:2]:
            print("  " + line(p))
    print()


def small_coins(term: str) -> None:
    """Tiny Solana coins DexScreener's search does not show (Jumtle, Poppy's brother:
    we tried the exact right name and reported "no coin", audit 30 Dec 2026)."""
    import follow  # local import: follow.py is optional here
    rows = follow.get("https://lite-api.jup.ag/tokens/v2/search?query=" + urllib.parse.quote(term))
    if rows is None:
        print("  Jupiter lookup failed: small coins NOT checked for this name.\n")
        return
    rows = [t for t in rows if follow.name_match(term, t) and int(t.get("holderCount") or 0) >= 20]
    rows.sort(key=lambda t: -int(t.get("holderCount") or 0))
    if rows:
        print(f"  Jupiter, incl. tiny coins ({len(rows)} with 20+ holders). Newest story coins often show here first:")
        for t in rows[:4]:
            pad = t.get("launchpad") or "no launchpad"
            print(f"  - {str(t.get('name'))[:40]} (${t.get('symbol')}): mcap ${float(t.get('mcap') or 0):,.0f}, "
                  f"{t.get('holderCount')} holders, {(follow.now() - follow.created(t)) / 86400:.1f} days old, {pad}"
                  f"{'' if pad in follow.APPROVED else ' (NOT approved: mention, never list as the coin)'} :: token {t.get('id')}")
    else:
        print("  Jupiter: no coin with this name and 20+ holders either.")
    print()


def main() -> None:
    terms = sys.argv[1:]
    if not terms:
        sys.exit(__doc__)
    for term in terms:
        check(term)
        small_coins(term)


if __name__ == "__main__":
    main()
