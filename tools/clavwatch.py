#!/usr/bin/env python3
"""Every-minute watcher for Clavicular coins (owner request, 5 Dec 2026).

Clavicular (Braden Peters) is the looksmaxxing streamer. The owner asked
for a scan every minute, and for THIS watch only to ignore the launchpad
rule: a Clavicular coin may launch by hand with its own fresh Meteora or
Raydium pool. So no coin is hidden for lacking a launchpad. Each coin
still gets a risk line (launchpad or not, mint/freeze authority, honeypot
signs, thin liquidity) so the owner can judge it.

Sources each minute:
  - DexScreener search for each watch word (all chains, all DEXes)
  - GeckoTerminal newest Solana pools (catches a pool before search indexes it)

Prints ONE line per interesting event (new coin, or a coin passing a
market-cap step) and nothing otherwise, so it can drive a Monitor.
State is kept in a JSON file so a restart does not re-alert.

Usage:
    python3 tools/clavwatch.py [--state FILE] [--once]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import safety  # noqa: E402

UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/126.0"
TERMS = ["clavicular", "clav", "looksmax", "looksmaxxing", "looksmaxxer", "mogging", "mogged", "mogger",
         "jestermaxxing", "braden peters", "frame mog", "heightmax", "mewing", "bonesmash"]
MATCH = re.compile(r"clav|looks ?max|mogg|mogger|jester ?max|braden|bone ?smash|height ?max|mewing|frame ?mog", re.I)
MAX_AGE_H = 72            # only fresh coins
MIN_LIQ = 3_000           # ignore empty pools
MIN_CURVE_MCAP = 8_000    # launch-curve coins: only once people have bought in
MIN_VOL_1H = 1_000        # skip dead coins
STEPS = [10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 5_000_000]


def get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def dex_search(term: str) -> list[dict]:
    data = get("https://api.dexscreener.com/latest/dex/search?q=" + urllib.parse.quote(term))
    return data.get("pairs") or []


def gecko_new_solana() -> list[str]:
    """Token addresses of the newest Solana pools whose name matches."""
    out = []
    data = get("https://api.geckoterminal.com/api/v2/networks/solana/new_pools?page=1")
    for p in data.get("data", []):
        name = (p.get("attributes") or {}).get("name", "")
        if MATCH.search(name):
            base = ((p.get("relationships") or {}).get("base_token") or {}).get("data", {}).get("id", "")
            out.append(base.split("_", 1)[-1])
    return out


def dex_tokens(chain: str, addrs: list[str]) -> list[dict]:
    if not addrs:
        return []
    return get(f"https://api.dexscreener.com/tokens/v1/{chain}/{','.join(addrs[:30])}") or []


def risk(pair: dict) -> str:
    chain, token = pair["chainId"], pair["baseToken"]["address"]
    liq = (pair.get("liquidity") or {}).get("usd")  # None while on a launch curve
    mcap = pair.get("marketCap") or pair.get("fdv") or 0
    try:
        ok, why = safety.assess(chain, token, pair.get("pairAddress"), liq, mcap)
    except Exception as err:  # never let the check kill the watcher
        ok, why = False, f"check failed ({err})"
    extra = []
    if chain == "solana":
        try:
            g = (get(f"https://api.gopluslabs.io/api/v1/solana/token_security?contract_addresses={token}")
                 .get("result") or {})
            g = g.get(token) or (next(iter(g.values())) if g else {})
            if str((g.get("mintable") or {}).get("status")) == "1":
                extra.append("MINT AUTHORITY ON (supply can be inflated)")
            if str((g.get("freezable") or {}).get("status")) == "1":
                extra.append("FREEZE AUTHORITY ON")
        except Exception:
            extra.append("authority check failed")
    label = "launchpad/locked" if ok else "NO launchpad rule (owner waived it for this watch)"
    return f"{why} | {label}" + (" | " + "; ".join(extra) if extra else "")


def scan(state: dict) -> list[str]:
    now = time.time() * 1000
    pairs, errors = {}, 0
    for term in TERMS:
        try:
            for p in dex_search(term):
                pairs.setdefault(p.get("pairAddress"), p)
        except Exception:
            errors += 1
        time.sleep(0.3)
    try:
        for p in dex_tokens("solana", gecko_new_solana()):
            pairs.setdefault(p.get("pairAddress"), p)
    except Exception:
        errors += 1
    if errors > len(TERMS) // 2:
        state["fail_streak"] = state.get("fail_streak", 0) + 1
        if state["fail_streak"] in (5, 30):
            return [f"WATCHER PROBLEM: {errors} of {len(TERMS) + 1} sources failing for {state['fail_streak']} minutes"]
        return []
    state["fail_streak"] = 0

    # best pool per token
    best: dict[str, dict] = {}
    for p in pairs.values():
        base = p.get("baseToken") or {}
        if not MATCH.search(f"{base.get('name', '')} {base.get('symbol', '')}"):
            continue
        created = p.get("pairCreatedAt") or 0
        if not created or (now - created) / 3.6e6 > MAX_AGE_H:
            continue
        raw_liq = (p.get("liquidity") or {}).get("usd")
        liq = raw_liq or 0
        mcap = p.get("marketCap") or p.get("fdv") or 0
        vol1h = (p.get("volume") or {}).get("h1") or 0
        # Pools need real liquidity ($0 = pulled or fake). Coins still on a
        # launch curve (pump.fun etc.) report NO liquidity field, so for them
        # require buying past the ~$2-4k launch value. Both need live trading.
        on_curve = raw_liq is None
        if on_curve and mcap < MIN_CURVE_MCAP:
            continue
        if not on_curve and liq < MIN_LIQ:
            continue
        if vol1h < MIN_VOL_1H and (p.get("volume") or {}).get("h6", 0) < MIN_VOL_1H * 3:
            continue
        key = f"{p['chainId']}:{base.get('address')}"
        if key not in best or liq > ((best[key].get("liquidity") or {}).get("usd") or 0):
            best[key] = p

    events = []
    seen = state.setdefault("seen", {})
    for key, p in best.items():
        base = p["baseToken"]
        mcap = p.get("marketCap") or p.get("fdv") or 0
        liq = (p.get("liquidity") or {}).get("usd") or 0
        age_h = (now - p["pairCreatedAt"]) / 3.6e6
        vol1h = (p.get("volume") or {}).get("h1") or 0
        desc = (f"{base.get('name')} (${base.get('symbol')}) on {p['chainId']}/{p.get('dexId')}: mcap ${mcap:,.0f}, "
                f"liq ${liq:,.0f}, 1h vol ${vol1h:,.0f}, {age_h:.1f}h old :: {p.get('url')}")
        step = max([s for s in STEPS if mcap >= s], default=0)
        if key not in seen:
            seen[key] = {"step": step, "first": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")}
            if state.get("primed"):
                events.append(f"NEW CLAVICULAR COIN: {desc} || RISK: {risk(p)}")
            elif step:
                events.append(f"ALREADY LIVE AT START: {desc} || RISK: {risk(p)}")
        elif step > seen[key]["step"]:
            seen[key]["step"] = step
            events.append(f"PASSED ${step:,}: {desc}")
    state["primed"] = True
    return events


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="clavwatch_state.json")
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    state = json.load(open(args.state)) if os.path.exists(args.state) else {}
    while True:
        start = time.time()
        try:
            events = scan(state)
        except Exception as err:
            events = [f"WATCHER ERROR: {err}"]
        for e in events:
            print(e, flush=True)
        json.dump(state, open(args.state, "w"))
        if args.once:
            break
        time.sleep(max(5, 60 - (time.time() - start)))


if __name__ == "__main__":
    main()
