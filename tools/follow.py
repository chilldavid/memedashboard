#!/usr/bin/env python3
"""Meme Radar follower: never lose track of a coin or story again.

Why (audit, 30 Dec 2026): 24 coins on the dashboard went 5x or more after we
first showed them. 14 of them peaked more than a day later and 11 fell by half
first, but we had stopped looking and alerted on only 4. Two known stories got
their coin overnight (Baby Hedwig, Pope's dog Max took off) while nothing ran,
and Zhaki's coin launched a day after we listed the story.

Two commands:

  watch   Loops for some minutes. All sources are free.
          COINS     every coin listed or alerted in the last 7 days
                    (DexScreener). Prints a hit when one RECOVERS after a big
                    dip, or makes a big NEW HIGH.
          LAUNCH    stories on the board without a coin (Jupiter search):
                    prints a hit when a coin with that name gets real holders.
          FRESH     new Solana coins with real buyers (Jupiter), with the X
                    post or article that the coin itself links to.
          FORMING   several new coins linking the same post or article.
          Stops as soon as there is a hit, so it can be checked at once.
  score   Writes the scoreboard: what every alerted coin did afterwards.

A hit is a reason to LOOK, never an alert by itself. Backtest on 255 coins:
"price recovered" alone was followed by a lower price a day later in most
cases, just like any other coin. What made Max different was the story news.

Usage (DUMPS = the files that db_query/db_list saved for scans, alerts, quick,
hidden and tracker; order does not matter, the script recognises each):
    python3 tools/follow.py watch --state state.json --minutes 9 --until 40 DUMPS...
    python3 tools/follow.py watch --state state.json --minutes 9 --until 40 --night DUMPS...
    python3 tools/follow.py score --state state.json --out board.json DUMPS...

--state is created from the `tracker` dump the first time and updated after
that. Only uses the Python standard library.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/126.0"
DAYS = 7                     # how long a coin or story is followed
APPROVED = {"pump.fun", "stonkfun", "stonk.fun"}  # Solana launchpads the owner accepts
GENERIC = {"hippo", "cat", "dog", "the", "meme", "coin", "baby", "santa", "christmas", "monkey", "bear", "frog",
           "bird", "tiger", "doom", "trump", "elon", "gta", "gta6", "roblox", "claude", "openai", "grok", "pepe",
           "penguin", "panda", "camel", "hyena", "tofu", "split", "samurai", "fluffy", "puppy", "kitten", "sloth",
           "viking", "little guy", "baby hippo", "pygmy hippo", "2027", "2026", "new year", "happy new year"}


def now() -> float:
    return time.time()


def ts(value) -> float:
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get(url: str):
    """One polite GET. Returns None on failure: a missed cycle is fine."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        if err.code == 429:
            time.sleep(8)
    except Exception:
        pass
    return None


def money(n: float) -> str:
    return f"${n / 1e6:.2f}M" if n >= 1e6 else f"${n / 1e3:.0f}k"


# ---------------------------------------------------------------- database dumps

def load(paths: list[str]) -> dict[str, dict]:
    """Sort the dumped documents into collections by the fields they have."""
    out: dict[str, dict] = {"scans": {}, "alerts": {}, "quick": {}, "hidden": {}, "tracker": {}}

    def place(doc_id: str, d: dict) -> None:
        if "follow" in d:
            kind = "tracker"
        elif "hiddenAt" in d:
            kind = "hidden"
        elif "leads" in d:
            kind = "quick"
        elif "items" in d or "headline" in d:
            kind = "scans"
        elif "title" in d and "at" in d:
            kind = "alerts"
        else:
            return
        out[kind][doc_id] = d

    def walk(o) -> None:
        if isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            if isinstance(o.get("data"), dict) and (o.get("id") or o.get("doc_id")):
                place(str(o.get("id") or o.get("doc_id")), o["data"])
            else:
                for x in o.values():
                    if isinstance(x, (list, dict)):
                        walk(x)

    for path in paths:
        try:
            text = open(path, encoding="utf-8").read()
        except OSError as err:
            print(f"! cannot read {path}: {err}")
            continue
        try:
            walk(json.loads(text))
            continue
        except ValueError:
            pass
        for line in text.splitlines():
            start = line.find("{")
            if start >= 0:
                try:
                    walk(json.loads(line[start:]))
                except ValueError:
                    continue
    return out


def pair_of(url) -> str | None:
    m = re.search(r"dexscreener\.com/([a-z0-9]+)/([A-Za-z0-9]+)", str(url or ""))
    return f"{m.group(1)}/{m.group(2)}" if m else None


def tokens(thing: dict) -> list[dict]:
    coin = thing.get("coin")
    toks = coin.get("tokens") if isinstance(coin, dict) else None
    return [t for t in toks or [] if isinstance(t, dict) and pair_of(t.get("url"))]


def names_of(item: dict) -> list[str]:
    """Search names for a story: the item's `names`, else what the scan tried."""
    names = [n for n in item.get("names") or [] if isinstance(n, str)]
    if not names:
        note = ((item.get("coin") or {}).get("note") or "") if isinstance(item.get("coin"), dict) else ""
        m = re.search(r"[Nn]ames? tried[^:]*:\s*([^.]+)", note)
        if m:
            names = [x.strip(" '\"") for x in m.group(1).split(",")]
        names += [q for q in re.findall(r"['\"“‘]([^'\"”’]{4,30})['\"”’]", str(item.get("title") or ""))]
        names += [str(t).lstrip("$") for t in item.get("tickers") or []]
    out: list[str] = []
    for n in names:
        n = re.sub(r"\s+", " ", n).strip().lower()
        if len(n) >= (3 if re.search(r"[^\x00-\x7f]", n) else 4) and n not in GENERIC and n not in out:
            out.append(n)
    return out[:6]


def sync(db: dict, state: dict) -> tuple[dict, list]:
    """Bring the followed coins up to date with the scans and alerts."""
    coins, cut = state.setdefault("coins", {}), now() - DAYS * 86400
    hidden = set(db["hidden"])

    def is_hidden(slug: str) -> bool:
        return any(slug == h or slug.startswith(h + "-") for h in hidden)

    def add(slug, title, at, tok, alert) -> None:
        key = pair_of(tok["url"])
        t = ts(at)
        cap = float(tok.get("mcap") or 0)
        if not key or t < cut or cap <= 0 or is_hidden(str(slug)):
            return
        key = key.lower()
        c = coins.setdefault(key, {"slug": slug, "title": str(title or "")[:120], "sym": tok.get("symbol"),
                                   "at": iso(t), "m0": cap, "low": cap, "high": cap, "ping": cap})
        if t < ts(c["at"]):
            c.update(at=iso(t), m0=cap)
        if not c.get("seen"):  # not followed live yet: measure moves from the newest size we showed
            c["ping"] = c["low"] = cap
            c["high"] = max(c["high"], cap)
        if alert and not c.get("alert"):
            c["alert"] = iso(t)

    for d in sorted(db["scans"].values(), key=lambda d: str(d.get("at"))):
        for it in d.get("items") or []:
            for tok in tokens(it)[:2]:
                add(it.get("slug"), it.get("title"), d.get("at"), tok, False)
    for d in db["quick"].values():
        for lead in d.get("leads") or []:
            if isinstance(lead, dict):
                for tok in tokens(lead)[:1]:
                    add(lead.get("slug") or "quick-lead", lead.get("title"), d.get("at"), tok, False)
    for slug, d in db["alerts"].items():
        for tok in tokens(d)[:1]:
            add(slug, d.get("title"), d.get("at"), tok, True)
    for key in [k for k, c in coins.items() if ts(c["at"]) < cut or is_hidden(str(c["slug"]))]:
        del coins[key]

    stories: dict[str, dict] = {}
    for d in sorted(db["scans"].values(), key=lambda d: str(d.get("at"))):
        if ts(d.get("at")) < cut:
            continue
        for it in (d.get("items") or []) + (d.get("trends") or []):
            slug = str(it.get("slug") or "")
            if not slug or is_hidden(slug):
                continue
            s = stories.setdefault(slug, {"slug": slug, "since": ts(d.get("at")), "names": []})
            s["title"], s["coin"] = str(it.get("title") or "")[:120], bool(tokens(it))
            s["names"] = names_of(it) or s["names"]
    open_stories = [s for s in stories.values() if not s["coin"] and s["names"]]
    return coins, open_stories


# ---------------------------------------------------------------- watchers

def check_coins(coins: dict, night: bool) -> list[str]:
    hits, by_chain = [], {}
    for key in coins:
        chain, addr = key.split("/", 1)
        by_chain.setdefault(chain, []).append(addr)
    for chain, addrs in by_chain.items():
        for i in range(0, len(addrs), 30):
            data = get(f"https://api.dexscreener.com/latest/dex/pairs/{chain}/" + ",".join(addrs[i:i + 30])) or {}
            for p in data.get("pairs") or []:
                c = coins.get(f"{chain}/{p.get('pairAddress', '')}".lower())
                cap = float(p.get("marketCap") or p.get("fdv") or 0)
                liq = float((p.get("liquidity") or {}).get("usd") or 0)
                vol = float((p.get("volume") or {}).get("h1") or 0)
                if not c or cap <= 0:
                    continue
                age = (now() - ts(c.get("alert") or c["at"])) / 3600
                c["last"], c["seen"] = round(cap), iso(now())
                c["token"] = (p.get("baseToken") or {}).get("address")
                for name, hours in (("h1", 1), ("h24", 24), ("h72", 72)):
                    if name not in c and hours <= age <= hours * 1.5 + 1:
                        c[name] = round(cap)
                if cap > c["high"]:
                    c["high"], c["high_at"] = round(cap), iso(now())
                c["low"] = min(c["low"], round(cap))
                real = liq >= 5000 and vol >= 5000 and 30_000 <= cap <= 10_000_000
                dipped = c["low"] <= 0.6 * c["ping"]
                # 2x off the low and back above the level of the last ping, or a clear new high.
                step = 3 if night else 2
                if real and ((dipped and cap >= 2 * c["low"] and cap >= c["ping"]) or cap >= step * c["ping"]):
                    kind = "RECOVERED after a dip" if dipped else "NEW HIGH"
                    hits.append(f"COIN {kind}: {c['sym']} ({c['slug']}) now {money(cap)}, was {money(c['m0'])} when first "
                                f"listed {c['at'][5:16]} UTC, low {money(c['low'])}; 1h volume {money(vol)}, pool {money(liq)}"
                                f"{'; ALERTED before' if c.get('alert') else ''}\n  {p.get('url')}\n"
                                f"  Check: is there fresh news on this story in the last 12 hours?")
                    c["ping"], c["low"] = round(cap), round(cap)
            time.sleep(0.5)
    return hits


def created(t: dict) -> float:
    return ts((t.get("firstPool") or {}).get("createdAt"))


def link_of(t: dict) -> str:
    x, w = str(t.get("twitter") or ""), str(t.get("website") or "")
    pick = x if "/status/" in x else (w or x)
    return pick.split("?")[0] if "/status/" in pick else pick


def describe(t: dict) -> str:
    audit = t.get("audit") or {}
    pad = t.get("launchpad") or "no launchpad"
    pairs = get(f"https://api.dexscreener.com/tokens/v1/solana/{t.get('id')}") or []
    pairs = [p for p in pairs if isinstance(p, dict)] if isinstance(pairs, list) else []
    best = max(pairs, key=lambda p: float((p.get("liquidity") or {}).get("usd") or 0), default={})
    chart = best.get("url") or "no DexScreener page yet (do not list a link)"
    ok = "approved launchpad" if pad in APPROVED else "NOT an approved launchpad, cannot be the main coin"
    return (f"{t.get('name')} (${t.get('symbol')}) {money(float(t.get('mcap') or 0))}, {(now() - created(t)) / 3600:.1f}h old, "
            f"{t.get('holderCount') or 0} holders, real-buyer score {t.get('organicScoreLabel')}, top holders "
            f"{float(audit.get('topHoldersPercentage') or 0):.0f}%, {pad} ({ok})\n"
            f"  token {t.get('id')} :: {chart}\n"
            f"  its own links: {t.get('twitter') or '-'} | {t.get('website') or '-'}")


def name_match(query: str, t: dict) -> bool:
    """Exact name or ticker for one word; all characters in order for a phrase."""
    squeeze = lambda s: re.sub(r"[\s\W_]+", "", str(s or "").lower())
    q, name, sym = squeeze(query), squeeze(t.get("name")), squeeze(t.get("symbol"))
    if not q:
        return False
    if q in (name, sym):
        return True
    words = re.findall(r"\w+", str(t.get("name") or "").lower())
    return q in name if (" " in query or len(q) >= 8 or not q.isascii()) else q in words


def check_launch(story: dict, query: str, seen: dict, night: bool) -> list[str]:
    hits = []
    for t in get("https://lite-api.jup.ag/tokens/v2/search?query=" + urllib.parse.quote(query)) or []:
        cap, holders = float(t.get("mcap") or 0), int(t.get("holderCount") or 0)
        fresh = created(t) >= max(story["since"] - 2 * 86400, now() - DAYS * 86400)
        need = 200 if night else 60
        if t.get("id") in seen or not fresh or holders < need or cap < 12_000 or not name_match(query, t):
            continue
        seen[t["id"]] = iso(now())
        hits.append(f"LAUNCH: a coin for a story on the board: {story['title']} ({story['slug']})\n  " + describe(t))
    return hits


def check_fresh(seen: dict, known: set, night: bool) -> list[str]:
    hits, found = [], {}
    for path in ("toptrending/5m", "toptrending/1h", "toporganicscore/5m", "toporganicscore/1h"):
        for t in get(f"https://lite-api.jup.ag/tokens/v2/{path}?limit=100") or []:
            found[t.get("id")] = t
        time.sleep(1.1)
    for t in found.values():
        cap, holders, age = float(t.get("mcap") or 0), int(t.get("holderCount") or 0), (now() - created(t)) / 3600
        top = float((t.get("audit") or {}).get("topHoldersPercentage") or 0)
        if (t.get("id") in seen or t.get("id") in known or age > 12 or holders < (600 if night else 250) or not 25_000 <= cap <= 700_000
                or t.get("organicScoreLabel") not in ("medium", "high") or t.get("launchpad") not in APPROVED
                or top > 40 or not link_of(t)):
            continue
        seen[t["id"]] = iso(now())
        hits.append("FRESH coin with real buyers: " + describe(t))
    return hits


def note_links(groups: dict, seen: dict, need: int) -> list[str]:
    """New launches that all point at one post or article: a story is forming."""
    hits = []
    for t in get("https://lite-api.jup.ag/tokens/v2/recent") or []:
        link = link_of(t)
        if "/status/" in link or (link.startswith("http") and len(urllib.parse.urlparse(link).path) > 12):
            groups.setdefault(link, {})[t.get("dev") or t.get("id")] = str(t.get("name") or t.get("symbol"))
    for link, made in groups.items():
        if len(made) >= need and link not in seen:
            seen[link] = iso(now())
            hits.append(f"FORMING: {len(made)} different people launched a coin linking the same source: {link}\n  names: "
                        + ", ".join(sorted(set(made.values()))[:8]))
    return hits


def watch(args) -> None:
    db = load(args.dumps)
    state = read_state(args.state, db)
    coins, stories = sync(db, state)
    seen, groups = state.setdefault("seen", {}), {}
    jobs = [(s, n) for s in stories for n in s["names"]]
    if args.until is not None:
        left = (args.until - dt.datetime.now().minute) % 60 - dt.datetime.now().second / 60
        if left <= 0.5 or left > 54:
            print("SHIFT OVER: the next session starts soon. Save the state and scoreboard, then finish.")
            return
        args.minutes = min(args.minutes, left)
    print(f"following {len(coins)} coins and {len(stories)} stories without a coin ({len(jobs)} names), "
          f"{'night' if args.night else 'day'} rules, up to {args.minutes} min", flush=True)
    end, hits, next_coins, next_fresh = now() + args.minutes * 60, [], 0.0, 0.0
    turn = first_turn = int(state.get("turn") or 0)  # go on where the last run stopped
    first_run = not state.get("fresh_seeded")
    while now() < end and not hits:
        if now() >= next_coins:
            hits += check_coins(coins, args.night)
            next_coins = now() + 120
        if now() >= next_fresh:
            hits += check_fresh(seen, {c.get("token") for c in coins.values()}, args.night)
            next_fresh = now() + 180
        for _ in range(6):
            if jobs and now() < end:
                story, name = jobs[turn % len(jobs)]
                turn += 1
                hits += check_launch(story, name, seen, args.night)
                time.sleep(1.2)
        hits += note_links(groups, seen, 8 if args.night else 4)
        time.sleep(1.2)
        write_state(args.state, state)
    state["fresh_seeded"], state["turn"] = True, turn
    old = now() - 3 * 86400
    state["seen"] = {k: v for k, v in seen.items() if ts(v) > old}
    write_state(args.state, state)
    left = max(0, (end - now()) / 60)
    if hits:
        print(f"\n{len(hits)} HIT(S){' (first run: some may be hours old)' if first_run else ''}. "
              f"Check them, then run watch again for the rest of the shift.")
        for h in hits:
            print("\n- " + h)
    else:
        print(f"no hits; {turn - first_turn} of {len(jobs)} names searched in this run")
    alive = sum(1 for c in coins.values() if c.get("seen", "") > iso(now() - 1200))
    print(f"\n{alive} of {len(coins)} coins still trading on DexScreener; {left:.0f} min left of this run; {iso(now())}")


# ---------------------------------------------------------------- state and scoreboard

def read_state(path: str, db: dict) -> dict:
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    for doc in db["tracker"].values():
        return doc
    return {"follow": 1}


def write_state(path: str, state: dict) -> None:
    state["follow"], state["at"] = 1, iso(now())
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)
    os.replace(tmp, path)


def score(args) -> None:
    """One row per alerted coin: size at the alert, 1 day later, highest and now."""
    db = load(args.dumps)
    state = read_state(args.state, db)
    sync(db, state)
    calls = state.setdefault("calls", {})
    for slug, d in db["alerts"].items():
        toks = tokens(d)
        if not toks or not toks[0].get("mcap"):
            continue
        key = pair_of(toks[0]["url"]).lower()
        row = calls.setdefault(slug, {"slug": slug, "at": d.get("at"), "m0": round(float(toks[0]["mcap"]))})
        row.update(title=str(d.get("title") or slug)[:140], sym=toks[0].get("symbol"), url=toks[0]["url"], key=key)
    # Refresh live values, 30 pairs a call. A pair DexScreener no longer lists gets now = 0.
    by_chain: dict[str, list] = {}
    for row in calls.values():
        chain, addr = row["key"].split("/", 1)
        by_chain.setdefault(chain, []).append(addr)
    live, asked = {}, set()
    for chain, addrs in by_chain.items():
        addrs = sorted(set(addrs))
        for i in range(0, len(addrs), 30):
            data = get(f"https://api.dexscreener.com/latest/dex/pairs/{chain}/" + ",".join(addrs[i:i + 30]))
            if data is not None:
                asked |= {f"{chain}/{a}" for a in addrs[i:i + 30]}
                for p in data.get("pairs") or []:
                    live[f"{chain}/{p['pairAddress']}".lower()] = p
            time.sleep(0.5)
    for row in calls.values():
        p, c, age = live.get(row["key"]), state["coins"].get(row["key"], {}), (now() - ts(row["at"])) / 3600
        cap = float((p or {}).get("marketCap") or (p or {}).get("fdv") or 0)
        if cap:
            row["now"] = round(cap)
        elif p:  # known pair, no price right now: unknown, not dead
            row.pop("now", None)
        elif row["key"] in asked:
            row["now"] = 0  # DexScreener no longer lists it
        best = max(row.get("peak") or 0, row.get("now") or 0, row["m0"])
        if c.get("high_at", "") > str(row["at"]):
            best = max(best, c["high"])
        row["peak"] = best
        if "d1" not in row and age >= 24:
            # The follower notes the size one day after a coin's first alert; use it, or the value now if still close.
            if c.get("h24") and c.get("alert") == iso(ts(row["at"])):
                row["d1"] = c["h24"]
            elif age <= 30 and "now" in row:
                row["d1"] = row["now"]
    rows = sorted(calls.values(), key=lambda r: str(r["at"]), reverse=True)
    done = [r["d1"] / r["m0"] for r in rows if "d1" in r]
    summary = {"calls": len(rows), "measured": len(done), "up": sum(x > 1 for x in done),
               "median": round(sorted(done)[len(done) // 2], 2) if done else None,
               "doubled": sum(r["peak"] >= 2 * r["m0"] for r in rows), "delisted": sum(r.get("now") == 0 for r in rows)}
    write_state(args.state, state)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"at": iso(now()), "summary": summary, "calls": rows}, f, ensure_ascii=False)
    print(json.dumps(summary))


def main() -> None:
    ap = argparse.ArgumentParser(description="Follow coins and stories between scans.")
    ap.add_argument("command", choices=["watch", "score"])
    ap.add_argument("dumps", nargs="*")
    ap.add_argument("--state", required=True)
    ap.add_argument("--minutes", type=float, default=9)
    ap.add_argument("--until", type=int, help="stop at this minute of the hour (40), so sessions do not overlap")
    ap.add_argument("--night", action="store_true")
    ap.add_argument("--out", default="board.json")
    args = ap.parse_args()
    (watch if args.command == "watch" else score)(args)


if __name__ == "__main__":
    main()
