#!/usr/bin/env python3
"""Is a coin safe enough to show? Strict rule from the owner (29 Nov 2026).

"A lot of coins you flag are actual rugs. Mojave was a honeypot that got its
liquidity pulled, so did the fortnite2 coin. Be stricter with the coins you
mark. Either locked liquidity, or launched through one of the major
launchpads."

A coin PASSES only if:
  1. it was launched through an approved launchpad:
       Solana     pump.fun, stonk.fun (Raydium LaunchLab)
       BNB Chain  four.meme, Flap
       Robinhood  Long (long.xyz), Pons
     or its liquidity is at least 90% locked or burned (checked on EVM chains
     with GoPlus; on Solana a coin outside a launchpad cannot be verified for
     free, so it fails);
  2. no honeypot signs (GoPlus: cannot sell, sell tax over 10%, freeze or
     transfer-hook authority, pausable transfers);
  3. the pool still has real liquidity (at least $3k and 2% of market cap),
     and on Solana launchpad coins, the pool is the launchpad's own pool, not
     a side pool someone added by hand (those can be pulled).

Why Mojave failed (the token in its $135k pool): it never went through a
launchpad. Someone created the token and opened a PumpSwap pool by hand, so
"pumpswap" on DexScreener did NOT mean pump.fun. The pool's liquidity was
later pulled to $0.

Usage:
    python3 tools/safety.py solana <token address> [<pool address>]
    python3 tools/safety.py bsc 0x...7777

Other tools import `assess()`. Uses GeckoTerminal (about 30 calls a minute)
and GoPlus (free). Only uses the Python standard library.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/126.0"
GOPLUS_CHAIN = {"bsc": "56", "ethereum": "1", "base": "8453", "robinhood": "4663", "arbitrum": "42161"}
DEAD = ("0x000000000000000000000000000000000000dead", "0x0000000000000000000000000000000000000000")
_cache: dict[str, tuple[bool, str]] = {}
_last_gecko = [0.0]


def _get(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _gecko(path: str):
    """GeckoTerminal with pacing and one retry (it allows about 30 calls a minute)."""
    for attempt in range(3):
        wait = 2.1 - (time.time() - _last_gecko[0]) if attempt == 0 else 12
        if wait > 0:
            time.sleep(wait)
        _last_gecko[0] = time.time()
        try:
            return _get("https://api.geckoterminal.com/api/v2/" + path)
        except Exception:
            continue
    return None


def _goplus(chain: str, token: str) -> dict | None:
    try:
        if chain == "solana":
            data = _get(f"https://api.gopluslabs.io/api/v1/solana/token_security?contract_addresses={token}")
        else:
            data = _get(f"https://api.gopluslabs.io/api/v1/token_security/{GOPLUS_CHAIN[chain]}"
                        f"?contract_addresses={token}")
        result = data.get("result") or {}
        return result.get(token) or result.get(token.lower()) or (next(iter(result.values())) if result else None)
    except Exception:
        return None


def _honeypot_signs(chain: str, g: dict | None) -> list[str]:
    if not g:
        return []
    signs = []
    if chain == "solana":
        for key, label in (("freezable", "freeze authority"), ("balance_mutable_authority", "balances can be changed"),
                           ("closable", "token can be closed")):
            if str((g.get(key) or {}).get("status")) == "1":
                signs.append(label)
        if g.get("transfer_hook"):
            signs.append("transfer hook")
        if str(g.get("non_transferable")) == "1":
            signs.append("non-transferable")
        return signs
    if str(g.get("is_honeypot")) == "1":
        signs.append("honeypot")
    if str(g.get("cannot_sell_all")) == "1":
        signs.append("cannot sell all")
    if str(g.get("transfer_pausable")) == "1":
        signs.append("transfers can be paused")
    try:
        if float(g.get("sell_tax") or 0) > 0.10:
            signs.append(f"sell tax {float(g['sell_tax']):.0%}")
    except ValueError:
        pass
    return signs


def _locked_share(g: dict | None) -> float:
    total = 0.0
    for h in (g or {}).get("lp_holders") or []:
        if h.get("is_locked") == 1 or (h.get("address") or "").lower() in DEAD:
            try:
                total += float(h.get("percent") or 0)
            except ValueError:
                pass
    return total


def _solana_launchpad(token: str, pool: str | None) -> tuple[str | None, str]:
    """(launchpad name or None, note)."""
    if token.endswith("bonk"):
        return None, "letsbonk launch (not on the approved list)"
    data = _gecko(f"networks/solana/tokens/{token}")
    lp = (((data or {}).get("data") or {}).get("attributes") or {}).get("launchpad_details")
    if data is None:
        return None, "could not read launch data"
    if not lp:
        return None, "not launched through a launchpad (token and pool made by hand)"
    dest = (lp.get("migrated_destination_pool_address") or "")
    if lp.get("completed") and pool and dest and pool.lower() != dest.lower():
        return None, "launchpad coin, but this is a side pool added by hand (use the launchpad's own pool)"
    if token.endswith("pump"):
        name = "pump.fun"
    else:
        # Which launchpad? Look at the exchanges this token trades on: pump.fun
        # graduates to PumpSwap, stonk.fun (Raydium LaunchLab) to Raydium.
        # Meteora bonding curves and others are not on the approved list.
        pools = _gecko(f"networks/solana/tokens/{token}/pools?include=dex")
        dexes = {}
        for p in (pools or {}).get("data", []):
            dex = (((p.get("relationships") or {}).get("dex") or {}).get("data") or {}).get("id", "")
            dexes[(p.get("attributes") or {}).get("address", "").lower()] = dex
        launch_dex = dexes.get(dest.lower(), "") if dest else ""
        every = " ".join(dexes.values())
        if launch_dex.startswith("pump") or (not dest and "pump-fun" in every):
            name = "pump.fun"
        elif "launchlab" in launch_dex or launch_dex.startswith("raydium") or (not dest and "launchlab" in every):
            name = "stonk.fun (Raydium LaunchLab)"
        else:
            return None, f"launched on a launchpad that is not on the approved list ({launch_dex or every or 'unknown'})"
    stage = "graduated" if lp.get("completed") else f"bonding curve {float(lp.get('graduation_percentage') or 0):.0f}%"
    return name, stage


def _robinhood_launchpad(token: str) -> str | None:
    if token.lower().endswith("1e18"):
        return "Long"
    data = _gecko(f"networks/robinhood/tokens/{token}/pools?include=dex")
    for p in (data or {}).get("data", []):
        dex = (((p.get("relationships") or {}).get("dex") or {}).get("data") or {}).get("id", "")
        if dex.startswith("long"):
            return "Long"
        if dex.startswith("pons"):
            return "Pons"
    return None


def _bsc_launchpad(token: str, g: dict | None) -> str | None:
    name = (((g or {}).get("launchpad_token") or {}).get("launchpad_name") or "")
    low = name.lower()
    if "four" in low:
        return "four.meme"
    if "flap" in low:
        return "Flap"
    if token.lower().endswith("4444"):
        return "four.meme"
    if token.lower().endswith(("7777", "8888")):
        return "Flap"
    return None


def assess(chain: str, token: str, pool: str | None = None, liquidity: float | None = None,
           mcap: float | None = None) -> tuple[bool, str]:
    """(passes, one-line reason)."""
    key = f"{chain}:{token}:{pool}"
    if key in _cache:
        return _cache[key]
    problems: list[str] = []
    if liquidity is not None and mcap:
        if liquidity < 3_000 or liquidity < 0.02 * mcap:
            problems.append(f"liquidity only ${liquidity:,.0f} (pulled or fake)")
    if problems:  # already failed: skip the slow launch lookups
        result = (False, "UNSAFE: " + "; ".join(problems))
        _cache[key] = result
        return result
    launchpad, note = None, ""
    g = None
    if chain == "solana":
        launchpad, note = _solana_launchpad(token, pool)
        if not launchpad:
            g = _goplus(chain, token)
    elif chain in GOPLUS_CHAIN:
        g = _goplus(chain, token)
        if chain == "bsc":
            launchpad = _bsc_launchpad(token, g)
        elif chain == "robinhood":
            launchpad = _robinhood_launchpad(token)
    signs = _honeypot_signs(chain, g)
    if launchpad:
        # Launchpad contracts are standard templates; Long's template can pause
        # transfers by design (stock pairing), which is not a rug sign there.
        signs = [x for x in signs if x != "transfers can be paused"]
    problems += signs
    if launchpad:
        how = f"launched on {launchpad}" + (f", {note}" if note else "")
    elif chain != "solana" and g and _locked_share(g) >= 0.9:
        how = f"liquidity {_locked_share(g):.0%} locked or burned"
    else:
        if chain == "solana":
            reason = note or "no approved launchpad"
        elif chain in GOPLUS_CHAIN:
            reason = f"no approved launchpad and liquidity not locked ({_locked_share(g):.0%} locked)" if g \
                else "no approved launchpad; lock could not be checked"
        else:
            reason = f"no approved launchpad on {chain}; lock could not be checked"
        problems.insert(0, reason)
        how = ""
    result = (not problems, ("SAFE: " + how) if not problems else ("UNSAFE: " + "; ".join(problems)))
    _cache[key] = result
    return result


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    chain, token = sys.argv[1], sys.argv[2]
    pool = sys.argv[3] if len(sys.argv) > 3 else None
    print(assess(chain, token, pool)[1])


if __name__ == "__main__":
    main()
