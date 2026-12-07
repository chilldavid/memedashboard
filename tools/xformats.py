#!/usr/bin/env python3
"""Rising image/text FORMATS on X ("How I see every ___").

Built after "How I See" (7 Dec 2026). The X format "How I see every ___"
(a picture captioned with how the poster sees a group) started on 6 Dec
22:28 UTC (@irabukht, 551 likes), then @venturetwins (625 likes) at 02:01.
$SEE was minted on pump.fun at 06:54, graduated at 12:52 and ran while the
format peaked around 15:00 (@MitcheIl "How I see every big AI CEO", 2.8k
likes). All three scans that day missed it: X formats never show up in
trend lists (those list names and hashtags), the crypto-news tool only reads
news accounts, and X user timelines cannot be read for most big accounts.

What works: an X search for the format's opening words returns mostly FRESH
posts. So this tool searches a list of common format openers, keeps posts
from the last N hours, and reports:
  1. openers that SEVERAL different accounts posted recently (a format), and
  2. new repeated openings (the first 3-4 words shared by 3+ authors) found
     in those results, so a brand-new format with an unlisted opener can
     still surface.

The format's own words are the ticker ("How I See", $SEE): run
coincheck.py on the opener.

Costs 1 ScrapeCreators credit per opener (about 25 per run). The key is
injected by the network proxy; this file only sends a placeholder header.

Usage:
    python3 tools/xformats.py [--hours 18] [--extra "phrase one,phrase two"]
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
OPENERS = [
    "how i see every", "how i see", "how it feels to", "every * be like", "pov:", "me when",
    "starter pack", "nobody:", "tell me you", "things that just make sense", "the duality of",
    "what my friends think i do", "you vs the guy", "if * was a person", "rate my", "chat is this real",
    "core memory", "i'm in my * era", "they don't know", "real ones know", "how it started",
    "girls when", "guys when", "mfw", "this is what * looks like", "the * to * pipeline",
    "average * enjoyer", "me explaining", "how my * sees me", "hear me out",
]
NOW = dt.datetime.now(dt.timezone.utc)


def starts_with(query: str, text: str) -> bool:
    """Does the post OPEN with the format (after any @mentions)? '*' = one or two words."""
    words = [re.escape(w).replace(r"\*", r"[\w'#$-]+(?: [\w'#$-]+)?") for w in query.split()]
    pattern = r"^(?:@\w+ )*\W*" + r"\W+".join(words).replace(r"\W+[\w'#$-]+", r"\W+[\w'#$-]+")
    return re.match(pattern, text.lower()) is not None


def search(query: str) -> tuple[str, list[dict], str | None]:
    url = SC + "?" + urllib.parse.urlencode({"query": f'"{query}"' if "*" not in query else query})
    req = urllib.request.Request(url, headers={"User-Agent": "meme-radar", **KEY})
    data, err = None, None
    for _ in range(2):  # the search sometimes answers 500 once
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.load(resp)
            break
        except Exception as e:
            err = str(e)
    if data is None:
        return query, [], err
    posts = []
    for t in data.get("posts") or data.get("tweets") or []:
        legacy = t.get("legacy") or t
        try:
            when = dt.datetime.strptime(legacy.get("created_at", ""), "%a %b %d %H:%M:%S %z %Y")
        except ValueError:
            continue
        url = t.get("url") or ""
        m = re.search(r"x\.com/([^/]+)/status", url)
        text = " ".join((legacy.get("full_text") or "").split())
        posts.append({"when": when, "author": (m.group(1) if m else "?").lower(), "text": text,
                      "likes": legacy.get("favorite_count") or 0, "url": url})
    return query, posts, None


def opening(text: str, n: int) -> str:
    words = re.findall(r"[a-z']+", re.sub(r"https?://\S+", " ", text.lower()))
    return " ".join(words[:n]) if len(words) >= n else ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=18)
    ap.add_argument("--extra", help="comma-separated extra openers to search")
    args = ap.parse_args()
    queries = OPENERS + ([q.strip().lower() for q in args.extra.split(",")] if args.extra else [])
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(search, queries))

    fresh_all, rows, failed = {}, [], []
    for q, posts, err in results:
        if err:
            failed.append(f"{q} ({err})")
            continue
        fresh = [p for p in posts if (NOW - p["when"]).total_seconds() <= args.hours * 3600]
        for p in fresh:
            fresh_all[p["url"]] = p
        fresh = [p for p in fresh if starts_with(q, p["text"])]
        authors = {p["author"] for p in fresh}
        likes = sum(p["likes"] for p in fresh)
        if len(authors) >= 2:
            top = max(fresh, key=lambda p: p["likes"])
            first = min(fresh, key=lambda p: p["when"])
            rows.append((len(authors), likes, q, top, first))
    rows.sort(key=lambda r: (r[0] >= 3 or r[1] >= 500, r[1]), reverse=True)

    print(f"## X formats, last {args.hours:.0f}h ({len(fresh_all)} fresh posts from {len(queries) - len(failed)} searches)")
    print("A FORMAT is the same opening words posted by several different accounts. Flag one when 3+ accounts "
          "or 500+ likes in total; its words are the ticker ('How I See' -> $SEE, 7 Dec): run coincheck.py on it.")
    for n, likes, q, top, first in rows[:15]:
        flag = "RISING " if (n >= 3 or likes >= 500) else ""
        age = (NOW - first["when"]).total_seconds() / 3600
        print(f"- {flag}\"{q}\": {n} accounts, {likes:,} likes, first {age:.0f}h ago :: top: @{top['author']} "
              f"({top['likes']:,}): {top['text'][:120]} :: {top['url']}")
    if not rows:
        print("(no opener posted by two or more accounts)")

    # Brand-new openers: shared first words across the fresh posts.
    print("\n## Repeated openings (3+ authors), may be a new format")
    shown = 0
    for n in (4, 3):
        groups: dict[str, dict] = collections.defaultdict(lambda: {"authors": set(), "likes": 0, "url": ""})
        for p in fresh_all.values():
            o = opening(p["text"], n)
            if o:
                g = groups[o]
                g["authors"].add(p["author"])
                g["likes"] += p["likes"]
                g["url"] = g["url"] or p["url"]
        for o, g in sorted(groups.items(), key=lambda kv: kv[1]["likes"], reverse=True):
            if len(g["authors"]) >= 3 and shown < 10:
                print(f"- \"{o}\": {len(g['authors'])} accounts, {g['likes']:,} likes :: {g['url']}")
                shown += 1
    if not shown:
        print("(none)")
    if failed:
        print("\n(failed: " + "; ".join(failed) + ")")


if __name__ == "__main__":
    main()
