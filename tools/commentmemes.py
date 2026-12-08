#!/usr/bin/env python3
"""Comment memes: a word or phrase people paste under unrelated posts.

Built after "Washington" (8 Dec 2026). Creator Emmett Scott got people to
comment "Washington" under random posts; it lived in COMMENTS on Instagram
and TikTok for about two weeks, and a 1.27M-play reel joined in on 6 Dec.
On 7 Dec TikTok filled with "why is everyone commenting Washington" and
"stop saying Washington" videos. $Washington was minted that evening (about
23:00 UTC) and ran past $130k by the next morning. Our scans first listed it
on 8 Dec, a day late: no tool reads comments, and "Washington" is too
common a word to stand out on its own.

What CAN be seen: a comment meme makes people post videos and posts ABOUT
it ("why is everyone commenting X", "stop saying X", "what does X mean").
This tool searches TikTok (last day) and X for those question phrases,
pulls out the word or phrase they are about, and counts how many different
accounts ask about the same one. That word is the ticker.

Costs about 1 ScrapeCreators credit per search (about 22 per run, plus 2 per candidate checked). The key is
injected by the network proxy; this file only sends a placeholder header.

Usage:
    python3 tools/commentmemes.py [--window yesterday|this-week]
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

SC = "https://api.scrapecreators.com"
KEY = {"x-api-key": "proxy-injected"}
QUESTIONS = [
    "why is everyone commenting", "why is everyone saying", "why does everyone comment",
    "stop commenting", "stop saying", "what does everyone mean by", "why is everyone typing",
    "everyone in the comments saying", "everyone keeps commenting", "why do people keep commenting",
    "why are people commenting",
]
# The word after these phrases is the meme. Stops at punctuation or filler.
EXTRACT = re.compile(
    r"(?:everyone|everybody|people|y'?all|u guys|you guys)?\s*(?:keep |is |are )?"
    r"(?:commenting|comment|saying|say|typing|spamming|writing)\s+(?:the word\s+)?"
    r"[\"'“‘]?([a-z0-9$#][a-z0-9 '$#-]{1,30}?)[\"'”’]?(?=\s+(?:on|under|in|every|everywhere|all|for|at|lol|lmao|bro|"
    r"why|when|and|or|to|is|i|the|this|$)|[?!.,…\n]|$)",
    re.I)
SKIP = {"it", "that", "this", "the", "this word", "that word", "stuff", "things", "something", "nothing", "anything",
        "what", "hi", "hello", "first", "me", "you", "sorry", "no", "yes", "please", "thank you", "thanks", "on",
        "everything", "goodbye", "bye", "ok", "okay", "lol", "a", "this trend", "this sound", "can", "my name",
        "i", "we", "they", "he", "she", "your name", "his name", "her name"}
NOW = dt.datetime.now(dt.timezone.utc)


def get(path: str, **params):
    url = SC + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "meme-radar", **KEY})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.load(resp)
        except Exception:
            if attempt:
                raise
    return {}


def tiktok(q: str, window: str) -> list[dict]:
    try:
        data = get("/v1/tiktok/search/keyword", query=q, date_posted=window, sort_by="relevance")
    except Exception:
        return []
    out = []
    for item in data.get("search_item_list") or []:
        v = item.get("aweme_info") or item
        author = (v.get("author") or {}).get("unique_id") or "?"
        out.append({"src": "TikTok", "author": author.lower(), "text": v.get("desc") or "",
                    "reach": (v.get("statistics") or {}).get("play_count") or 0,
                    "url": f"https://www.tiktok.com/@{author}/video/{v.get('aweme_id')}"})
    return out


def x(q: str, hours: float) -> list[dict]:
    try:
        data = get("/v1/twitter/search/posts", query=f'"{q}"')
    except Exception:
        return []
    out = []
    for t in data.get("posts") or data.get("tweets") or []:
        legacy = t.get("legacy") or t
        try:
            when = dt.datetime.strptime(legacy.get("created_at", ""), "%a %b %d %H:%M:%S %z %Y")
        except ValueError:
            continue
        if (NOW - when).total_seconds() > hours * 3600:
            continue
        url = t.get("url") or ""
        m = re.search(r"x\.com/([^/]+)/status", url)
        out.append({"src": "X", "author": (m.group(1) if m else "?").lower(),
                    "text": " ".join((legacy.get("full_text") or "").split()),
                    "reach": legacy.get("favorite_count") or 0, "url": url})
    return out


def terms(text: str) -> set[str]:
    """Words the post asks about. Must be in quotes or Capitalised in the post (a name-like
    word), not a hashtag, at most three words."""
    found = set()
    for m in EXTRACT.finditer(text):
        raw = m.group(1).strip(" '\"-")
        start = m.start(1)
        quoted = start > 0 and text[start - 1] in "\"'“‘"
        if not (quoted or raw[:1].isupper() or raw[:1].isdigit() or raw[:1] == "$"):
            continue
        t = re.sub(r"\s+", " ", raw.lower())
        t = re.sub(r"\s+(?:on|under|in|every|everywhere|all)$", "", t)
        if not t or t.startswith("#") or t in SKIP or len(t.split()) > 3:
            continue
        if t.isdigit() and len(t) < 2:
            continue
        found.add(t)
    return found


def verify(term: str, window: str) -> dict:
    """Second check: search TikTok for the word itself; count accounts posting about it."""
    posts = tiktok(f"{term} comments", window) + tiktok(f"why is everyone saying {term}", window)
    about = re.compile(r"comment|saying|says|keep(?:s)? say|spam|meme|why (?:is|does|do) every|what does .{0,20}mean|trend",
                       re.I)
    hits = {p["url"]: p for p in posts if term in p["text"].lower() and about.search(p["text"])}
    authors = {p["author"] for p in hits.values()}
    top = max(hits.values(), key=lambda p: p["reach"], default=None)
    return {"authors": authors, "plays": sum(p["reach"] for p in hits.values()), "top": top}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", default="yesterday", choices=["yesterday", "this-week"])
    args = ap.parse_args()
    hours = 30 if args.window == "yesterday" else 24 * 7
    jobs = [("t", q) for q in QUESTIONS] + [("x", q) for q in QUESTIONS]
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda j: tiktok(j[1], args.window) if j[0] == "t" else x(j[1], hours), jobs))

    by_term: dict[str, dict] = collections.defaultdict(lambda: {"authors": set(), "reach": 0, "src": set(), "top": None})
    seen = set()
    for posts in results:
        for p in posts:
            if p["url"] in seen:
                continue
            seen.add(p["url"])
            for t in terms(p["text"]):
                e = by_term[t]
                e["authors"].add(p["author"])
                e["reach"] += p["reach"]
                e["src"].add(p["src"])
                if not e["top"] or p["reach"] > e["top"]["reach"]:
                    e["top"] = p
    rows = sorted(by_term.items(), key=lambda kv: (len(kv[1]["authors"]), kv[1]["reach"]), reverse=True)[:8]
    with ThreadPoolExecutor(max_workers=4) as pool:
        checks = list(pool.map(lambda kv: verify(kv[0], args.window), rows))

    print(f"## Comment memes ({args.window}; {len(seen)} posts asking 'why is everyone commenting/saying ...')")
    print("A word people ask about ('why is everyone commenting Washington') that several DIFFERENT accounts then "
          "post about is a comment meme (Washington, 8 Dec); the word is the ticker. CONFIRMED = 3+ accounts in the "
          "second search. Run coincheck.py on it and list it even with no coin.")
    out = []
    for (t, e), v in zip(rows, checks):
        n = len(v["authors"] | e["authors"])
        tag = "CONFIRMED " if len(v["authors"]) >= 3 else ""
        top = v["top"] or e["top"]
        out.append((bool(tag), n, v["plays"], f"- {tag}\"{t}\": asked by {len(e['authors'])}, posted about by "
                    f"{len(v['authors'])} accounts ({v['plays']:,} plays) :: {top['text'][:110]} :: {top['url']}"))
    for *_, line in sorted(out, key=lambda r: (r[0], r[1]), reverse=True):
        print(line)
    if not out:
        print("(no word found in 'why is everyone commenting ...' posts)")

if __name__ == "__main__":
    main()
