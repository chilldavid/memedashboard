#!/usr/bin/env python3
"""Meme Radar pulse: one quick sweep of what the internet is talking about right now.

Prints a plain-text digest of raw signals from free public sources. It makes no
judgement about what is memeable. That is the job of whoever reads the digest.

Usage:
    python3 tools/pulse.py            # everything
    python3 tools/pulse.py x kym      # only the named sections

Only uses the Python standard library, so there is nothing to install.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
TIMEOUT = 25


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", errors="replace")


def strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def feed_entries(xml_text: str) -> list[dict]:
    """Parse RSS or Atom into [{title, link, date}]."""
    root = ET.fromstring(xml_text)
    out = []
    for node in root.iter():
        if local(node.tag) not in ("item", "entry"):
            continue
        entry = {"title": "", "link": "", "date": ""}
        for child in node:
            name = local(child.tag)
            if name == "title":
                entry["title"] = strip_tags(child.text or "")
            elif name == "link":
                entry["link"] = (child.text or "").strip() or child.attrib.get("href", "")
            elif name in ("pubDate", "updated", "published"):
                entry["date"] = (child.text or "").strip()
        out.append(entry)
    return out


# ---------------------------------------------------------------- sections

def x_trends() -> list[str]:
    """X/Twitter US trends. Shows how long each trend has been on the list."""
    page = fetch("https://trends24.in/united-states/")
    hours = re.findall(r"<ol class=trend-card__list>(.*?)</ol>", page, re.S)
    lists = [[html.unescape(t) for t in re.findall(r"class=trend-link>([^<]+)", h)] for h in hours]
    if not lists:
        return ["(no data)"]
    lines = []
    for rank, name in enumerate(lists[0][:50], 1):
        streak = 0
        for older in lists:
            if name in older:
                streak += 1
            else:
                break
        age = "NEW this hour" if streak == 1 else f"on list ~{streak}h"
        lines.append(f"{rank:>2}. {name}  [{age}]")
    return lines


def google_trends() -> list[str]:
    root = ET.fromstring(fetch("https://trends.google.com/trending/rss?geo=US"))
    lines = []
    for item in root.iter("item"):
        title, traffic, news = "", "", ""
        for child in item:
            name = local(child.tag)
            if name == "title":
                title = child.text or ""
            elif name == "approx_traffic":
                traffic = child.text or ""
            elif name == "news_item" and not news:
                for sub in child:
                    if local(sub.tag) == "news_item_title":
                        news = strip_tags(sub.text or "")
        lines.append(f"{title} ({traffic} searches) :: {news}")
    return lines[:40]


def kym() -> list[str]:
    """Know Your Meme: newest entries plus the news feed. Best early-meme source."""
    lines = ["Newest entries:"]
    page = fetch("https://knowyourmeme.com/memes?sort=newest")
    seen = set()
    for href, body in re.findall(r'<a class="result" href="(/memes/[^"]+)">(.*?)</a>', page, re.S):
        if href in seen or href == "/memes/memes":
            continue
        seen.add(href)
        lines.append(f"- {strip_tags(body)} :: https://knowyourmeme.com{href}")
    lines.append("News feed:")
    for e in feed_entries(fetch("https://knowyourmeme.com/newsfeed.rss"))[:20]:
        lines.append(f"- {e['title']} ({e['date'][:16]}) :: {e['link']}")
    return lines


SUBREDDITS = [
    ("OutOfTheLoop", "people asking what a new meme or drama is"),
    ("memes", "mainstream meme formats"),
    ("MemeEconomy", "people calling rising formats"),
    ("aww", "viral animals"),
    ("interestingasfuck", "viral curiosities"),
    ("popculturechat", "celebrity and pop culture"),
    ("technology", "tech news"),
    ("CryptoCurrency", "what crypto people talk about"),
]


def reddit() -> list[str]:
    lines = []
    for sub, why in SUBREDDITS:
        lines.append(f"r/{sub} ({why}):")
        url = f"https://www.reddit.com/r/{sub}/top/.rss?t=day&limit=10"
        # Reddit rate-limits anonymous readers, so go slowly and retry once.
        for attempt in (1, 2):
            time.sleep(2 if attempt == 1 else 8)
            try:
                for e in feed_entries(fetch(url))[:8]:
                    lines.append(f"- {e['title']} :: {e['link']}")
                break
            except Exception as err:  # one blocked subreddit should not sink the rest
                if attempt == 2:
                    lines.append(f"- (failed: {err})")
    return lines


WIKI_SKIP = ("Main_Page", "Special:", "Wikipedia:", "Portal:", "File:", "Help:", "Category:")


def wikipedia() -> list[str]:
    """Most-read English Wikipedia pages. A sudden entrant is a person or thing in the news."""
    for back in (1, 2, 3):
        day = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=back)
        url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/"
               + day.strftime("%Y/%m/%d"))
        try:
            data = json.loads(fetch(url))
        except Exception:
            continue
        articles = data["items"][0]["articles"]
        lines = [f"(for {day:%Y-%m-%d})"]
        for a in articles:
            if a["article"].startswith(WIKI_SKIP):
                continue
            lines.append(f"- {a['article'].replace('_', ' ')} ({a['views']:,} views)")
            if len(lines) > 40:
                break
        return lines
    return ["(no data)"]


def bluesky() -> list[str]:
    data = json.loads(fetch("https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrendingTopics"))
    lines = []
    for t in data.get("topics", []) + data.get("suggested", []):
        desc = t.get("description") or ""
        lines.append(f"- {t.get('displayName') or t.get('topic')}" + (f" :: {desc}" if desc else ""))
    return lines[:30]


def news() -> list[str]:
    lines = []
    for label, url in (
        ("Top stories", "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"),
        ("Technology", "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en"),
        ("Entertainment", "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT?hl=en-US&gl=US&ceid=US:en"),
    ):
        lines.append(f"{label}:")
        for e in feed_entries(fetch(url))[:15]:
            lines.append(f"- {e['title']}")
    return lines


def polymarket() -> list[str]:
    """Prediction markets: what people are betting on, with dates. Good for future catalysts."""
    lines = []
    for label, query in (
        ("Most traded in the last 24h", "order=volume24hr&ascending=false&limit=30"),
        ("Newest markets", "order=startDate&ascending=false&limit=30"),
    ):
        lines.append(f"{label}:")
        events = json.loads(fetch("https://gamma-api.polymarket.com/events?closed=false&active=true&" + query))
        for e in events:
            vol = float(e.get("volume24hr") or 0)
            end = (e.get("endDate") or "")[:10]
            lines.append(f"- {e.get('title')} (24h vol ${vol:,.0f}, resolves {end or 'n/a'})"
                         f" :: https://polymarket.com/event/{e.get('slug')}")
    return lines


def dex() -> list[str]:
    """What memecoin traders are already minting and promoting. Tells you what is NOT early."""
    lines = ["CoinGecko trending coins:"]
    try:
        data = json.loads(fetch("https://api.coingecko.com/api/v3/search/trending"))
        for c in data.get("coins", [])[:15]:
            item = c["item"]
            lines.append(f"- {item['name']} (${item['symbol']}), market cap rank {item.get('market_cap_rank')}")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    lines.append("DexScreener most-boosted tokens (paid promotion, so already known):")
    try:
        boosts = json.loads(fetch("https://api.dexscreener.com/token-boosts/top/v1"))[:25]
        by_chain: dict[str, list[str]] = {}
        for b in boosts:
            by_chain.setdefault(b["chainId"], []).append(b["tokenAddress"])
        names = {}
        for chain, addrs in by_chain.items():
            pairs = json.loads(fetch(f"https://api.dexscreener.com/tokens/v1/{chain}/{','.join(addrs[:30])}"))
            for p in pairs:
                addr = p["baseToken"]["address"]
                best = names.get(addr)
                if not best or (p.get("liquidity", {}).get("usd") or 0) > best[1]:
                    names[addr] = (p, p.get("liquidity", {}).get("usd") or 0)
        for b in boosts:
            hit = names.get(b["tokenAddress"])
            if not hit:
                continue
            p = hit[0]
            mcap = p.get("marketCap") or p.get("fdv") or 0
            lines.append(f"- {p['baseToken']['name']} (${p['baseToken']['symbol']}, {p['chainId']},"
                         f" mcap ${mcap:,.0f}) :: {(b.get('description') or '')[:110]}")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    return lines


SECTIONS = {
    "x": ("X / TWITTER TRENDS (US)", x_trends),
    "google": ("GOOGLE SEARCH TRENDS (US)", google_trends),
    "kym": ("KNOW YOUR MEME", kym),
    "reddit": ("REDDIT TOP OF THE DAY", reddit),
    "wikipedia": ("WIKIPEDIA MOST READ", wikipedia),
    "bluesky": ("BLUESKY TRENDING", bluesky),
    "news": ("GOOGLE NEWS HEADLINES", news),
    "polymarket": ("POLYMARKET", polymarket),
    "dex": ("ALREADY TRADING (COINGECKO + DEXSCREENER)", dex),
}


def run(name: str) -> str:
    title, fn = SECTIONS[name]
    try:
        body = "\n".join(fn())
    except Exception as err:
        body = f"(source failed: {type(err).__name__}: {err})"
    return f"===== {title} =====\n{body}\n"


def main() -> None:
    wanted = [a for a in sys.argv[1:] if a in SECTIONS] or list(SECTIONS)
    unknown = [a for a in sys.argv[1:] if a not in SECTIONS]
    if unknown:
        sys.exit(f"Unknown section(s): {', '.join(unknown)}. Choose from: {', '.join(SECTIONS)}")
    print(f"Meme Radar pulse, {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC\n")
    with ThreadPoolExecutor(max_workers=len(wanted)) as pool:
        for block in pool.map(run, wanted):
            print(block)


if __name__ == "__main__":
    main()
