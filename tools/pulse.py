#!/usr/bin/env python3
"""Meme Radar pulse: one sweep of raw signals, earliest sources first.

The aim is to see things BEFORE Know Your Meme confirms them and before the
news writes about them. So the digest has two parts:

  EARLY    small, fresh signals: TikTok trends by first-seen date, brand-new
           meme templates, unconfirmed meme submissions, rising Reddit posts,
           Asian and Brazilian X trends, coin names being minted right now,
           newly opened prediction markets.
  LAGGING  what is already mainstream (Google, Wikipedia, headlines). Use it
           only to recognise what everyone has already seen.

It prints plain text and makes no judgement. Whoever reads it decides.

Usage:
    python3 tools/pulse.py                 # everything
    python3 tools/pulse.py tiktok mints    # only the named sections

Only uses the Python standard library, so there is nothing to install.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import html
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
TIMEOUT = 25
NOW = dt.datetime.now(dt.timezone.utc)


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


# ------------------------------------------------------------ EARLY sources

def tiktok() -> list[str]:
    """TikTok cannot be read directly, so use two trackers that watch it daily."""
    lines = ["Trendhaus, new trends by the date first seen (newest first, last 14 days):"]
    try:
        page = fetch("https://trendhaus.ai/tiktok-trends")
        pattern = re.compile(
            r'href="(/tiktok-trends/[^"]+)">([^<]+)</a>\s*<span[^>]*>First seen\s*<time dateTime="([\d-]+)"'
            r'.*?<p[^>]*>(.*?)</p>(.*?)</li>', re.S)
        for href, name, seen, desc, rest in pattern.findall(page):
            age = (NOW.date() - dt.date.fromisoformat(seen)).days
            if age > 14:
                continue
            kinds = [k for k in re.findall(r'rounded-full border[^>]*>([^<]+)<', rest)
                     if not k.lower().startswith(("brand", "use with"))]
            lines.append(f"- {html.unescape(name)} [first seen {seen}, {age}d ago; {', '.join(kinds) or 'trend'}]"
                         f" :: {strip_tags(desc)[:260]} :: https://trendhaus.ai{href}")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    lines.append("Tokchart, fastest-growing TikTok hashtags worldwide this week (free top 10):")
    try:
        page = strip_tags(re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", fetch("https://tokchart.com/tiktok-trending-hashtags"), flags=re.S))
        for rank, tag, growth in re.findall(r"(\d+) (?:\d+|–|New) (#\S+) ([+-]\d+%)", page)[:10]:
            lines.append(f"- {tag} {growth} (rank {rank})")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    lines.append("ViralRemix, trends whose daily new-video count is GROWING:")
    try:
        page = fetch("https://viralremix.org/tiktok-trends")
        pattern = re.compile(
            r'<a href="(/[^"]+)" class="group[^"]*">.*?<span class="block truncate[^"]*">([^<]+)</span>'
            r'<span class="line-clamp-2[^"]*">([^<]*)</span>.*?>([\d.,]+[KM]? / day)</span>'
            r'.*?(▲|▼)<!-- -->(\d+)<!-- -->%.*?rounded-full[^>]*>([^<]+)<', re.S)
        for href, name, desc, per_day, arrow, pct, stage in pattern.findall(page):
            if arrow == "▲":
                lines.append(f"- {html.unescape(name)} [{per_day}, up {pct}% vs last week, {stage}]"
                             f" :: {html.unescape(desc)[:160]} :: https://viralremix.org{href}")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    return lines


def kym() -> list[str]:
    """Newest Know Your Meme entries, including unconfirmed user submissions.

    A submission with no write-up yet is the useful kind. A confirmed entry
    with a news post means the meme is already widely known.
    """
    lines = []
    seen = set()
    for page_no in (1, 2, 3):
        try:
            page = fetch(f"https://knowyourmeme.com/memes?sort=newest&page={page_no}")
        except Exception as err:
            lines.append(f"- (page {page_no} failed: {err})")
            continue
        for tag in re.findall(r'<a class="item"[^>]*>', page):
            title = re.search(r'data-title="([^"]*)"', tag)
            href = re.search(r'href="(/memes/[^"]+)"', tag)
            author = re.search(r'data-author="([^"]*)"', tag)
            if not title or not href or href.group(1) in seen:
                continue
            seen.add(href.group(1))
            lines.append(f"- {html.unescape(title.group(1))} (added by {author.group(1) if author else '?'})"
                         f" :: https://knowyourmeme.com{href.group(1)}")
    return lines or ["(no data)"]


def templates() -> list[str]:
    """Imgflip's newest popular meme templates: formats people started using this week."""
    page = fetch("https://imgflip.com/memetemplates?sort=top-new")
    lines = []
    for href, name in re.findall(r'<h3 class="mt-title">\s*<a title="[^"]*" href="([^"]+)">([^<]+)</a>', page):
        lines.append(f"- {html.unescape(name)} :: https://imgflip.com{href}")
    return lines[:40] or ["(no data)"]


REDDIT_FEEDS = [
    ("Rising right now in meme communities",
     "memes+shitposting+whenthe+dankmemes+okbuddyretard+me_irl/rising/.rss?limit=30"),
    ("People asking what a new meme is",
     "OutOfTheLoop+PeterExplainsTheJoke+OutOfTheLoop/new/.rss?limit=25"),
    ("Viral animals today",
     "aww+AnimalsBeingDerps+AnimalsBeingBros+zoos+capybara/top/.rss?t=day&limit=25"),
    ("Streamer and TikTok moments today",
     "LivestreamFail+TikTokCringe+Kick+youtubedrama/top/.rss?t=day&limit=25"),
    ("AI image and video trends today (new filters and edit styles)",
     "ChatGPT+aivideo+StableDiffusion+midjourney+singularity/top/.rss?t=day&limit=25"),
    ("Memecoin traders today",
     "CryptoMoonShots+solana+memecoins+CryptoCurrency/top/.rss?t=day&limit=20"),
]


def reddit() -> list[str]:
    lines = []
    for label, path in REDDIT_FEEDS:
        lines.append(f"{label}:")
        # Reddit rate-limits anonymous readers, so go slowly and retry once.
        for attempt in (1, 2):
            time.sleep(4 if attempt == 1 else 20)
            try:
                for e in feed_entries(fetch("https://www.reddit.com/r/" + path))[:22]:
                    sub = re.search(r"/r/([^/]+)/", e["link"])
                    lines.append(f"- [{sub.group(1) if sub else '?'}] {e['title'][:170]} :: {e['link']}")
                break
            except Exception as err:  # one blocked feed should not sink the rest
                if attempt == 2:
                    lines.append(f"- (failed: {err})")
    return lines


def trend_lists(country: str) -> list[list[str]]:
    page = fetch(f"https://trends24.in/{country}/")
    hours = re.findall(r"<ol class=trend-card__list>(.*?)</ol>", page, re.S)
    return [[html.unescape(t) for t in re.findall(r"class=trend-link>([^<]+)", h)] for h in hours]


def streak(name: str, lists: list[list[str]]) -> int:
    count = 0
    for older in lists:
        if name in older:
            count += 1
        else:
            break
    return count


def x_trends() -> list[str]:
    """X trends. US: only what entered the list in the last 3 hours. Abroad: the top of the
    list, because animal and character memes often start in Japan, Thailand, Korea or Brazil."""
    lines = ["United States, entered the list within the last 3 hours:"]
    try:
        lists = trend_lists("united-states")
        for rank, name in enumerate(lists[0][:50], 1):
            hours = streak(name, lists)
            if hours <= 3:
                lines.append(f"- #{rank} {name} [{'new this hour' if hours == 1 else f'~{hours}h'}]")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    for country, label in (("japan", "Japan"), ("thailand", "Thailand"),
                           ("korea", "South Korea"), ("brazil", "Brazil")):
        lines.append(f"{label}, top 20 (translate, look for animals, characters, catchphrases):")
        try:
            lists = trend_lists(country)
            lines.append("  " + " | ".join(f"{n} ({streak(n, lists)}h)" for n in lists[0][:20]))
        except Exception as err:
            lines.append(f"- (failed: {err})")
    return lines


STOP_NAMES = {"sol", "usdc", "usdt", "weth", "eth", "test", "coin", "token", "the", "official"}


def mints() -> list[str]:
    """Names of coins created in the last hours. When several unrelated people mint the
    same name, traders have just noticed something. That name is worth looking up."""
    names: list[tuple[str, str]] = []
    for network, pages in (("solana", 5), ("base", 2), ("bsc", 1)):
        for page_no in range(1, pages + 1):
            try:
                data = json.loads(fetch(
                    f"https://api.geckoterminal.com/api/v2/networks/{network}/new_pools?page={page_no}"))
                for pool in data.get("data", []):
                    names.append((pool["attributes"]["name"].split(" / ")[0].strip(), network))
            except Exception:
                pass
            time.sleep(0.4)
    counts = Counter(n.lower() for n, _ in names if n.lower() not in STOP_NAMES and len(n) > 1)
    lines = [f"{len(names)} newest pools read. Names minted more than once:"]
    repeated = [(n, c) for n, c in counts.most_common(40) if c >= 2]
    lines += [f"- {n} x{c}" for n, c in repeated] or ["- (none)"]
    singles = sorted({n for n, _ in names if counts.get(n.lower(), 0) == 1})
    lines.append("All other new names: " + ", ".join(singles)[:2500])
    lines.append("Newest tokens that bought a DexScreener profile (description shows the story they tell):")
    try:
        for token in json.loads(fetch("https://api.dexscreener.com/token-profiles/latest/v1"))[:30]:
            desc = re.sub(r"\s+", " ", token.get("description") or "")[:150]
            if desc:
                lines.append(f"- [{token.get('chainId')}] {desc} :: {token.get('url')}")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    return lines


def markets() -> list[str]:
    """Newly opened prediction markets, sports and coin prices left out. A new market means
    people have just started betting on something, often an event with a rumour attached."""
    lines = []
    seen = set()
    for tag in ("pop-culture", "ai", "elon-musk", "tech", "science", "world", "politics"):
        try:
            events = json.loads(fetch(
                "https://gamma-api.polymarket.com/events?closed=false&active=true"
                f"&order=startDate&ascending=false&limit=15&tag_slug={tag}"))
        except Exception as err:
            lines.append(f"- ({tag} failed: {err})")
            continue
        lines.append(f"{tag}:")
        for e in events:
            if e.get("slug") in seen:
                continue
            seen.add(e.get("slug"))
            vol = float(e.get("volume24hr") or 0)
            lines.append(f"- {e.get('title')} (opened {(e.get('startDate') or '')[:10]}, 24h vol ${vol:,.0f},"
                         f" resolves {(e.get('endDate') or '')[:10] or 'n/a'})"
                         f" :: https://polymarket.com/event/{e.get('slug')}")
    return lines or ["(no data)"]


def crypto_news() -> list[str]:
    """Crypto-industry news from the last 24 hours. Big deals, launches and conference
    announcements (acquisitions, listings, new products) get minted within hours, usually
    as the mascot or brand of whatever was announced. Example: Solana Foundation took a
    majority stake in CoinGecko on 17 Nov 2026, and its mascot Gekko was minted the same day."""
    lines = []
    cutoff = NOW - dt.timedelta(hours=24)
    for label, url in (("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
                       ("The Block", "https://www.theblock.co/rss.xml"),
                       ("Cointelegraph", "https://cointelegraph.com/rss"),
                       ("Decrypt", "https://decrypt.co/feed")):
        try:
            entries = feed_entries(fetch(url))
        except Exception as err:
            lines.append(f"- ({label} failed: {err})")
            continue
        for e in entries[:25]:
            try:
                when = email.utils.parsedate_to_datetime(e["date"])
                if when.tzinfo and when < cutoff:
                    continue
            except Exception:
                pass
            lines.append(f"- [{label}] {e['title']} :: {e['link']}")
    return lines or ["(no data)"]


# ---------------------------------------------------------- LAGGING sources

def mainstream() -> list[str]:
    """What everyone has already seen. Anything here is late by definition."""
    lines = ["Google search trends (US):"]
    try:
        root = ET.fromstring(fetch("https://trends.google.com/trending/rss?geo=US"))
        for item in list(root.iter("item"))[:15]:
            title = next((c.text for c in item if local(c.tag) == "title"), "")
            traffic = next((c.text for c in item if local(c.tag) == "approx_traffic"), "")
            lines.append(f"- {title} ({traffic})")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    lines.append("Wikipedia most read yesterday:")
    try:
        for back in (1, 2, 3):
            day = NOW - dt.timedelta(days=back)
            try:
                data = json.loads(fetch(
                    "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/"
                    + day.strftime("%Y/%m/%d")))
            except Exception:
                continue
            shown = 0
            for a in data["items"][0]["articles"]:
                if a["article"].startswith(("Main_Page", "Special:", "Wikipedia:", "Portal:", "File:")):
                    continue
                lines.append(f"- {a['article'].replace('_', ' ')} ({a['views']:,})")
                shown += 1
                if shown >= 25:
                    break
            break
    except Exception as err:
        lines.append(f"- (failed: {err})")
    lines.append("Headlines:")
    try:
        for e in feed_entries(fetch("https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"))[:12]:
            lines.append(f"- {e['title']}")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    lines.append("Know Your Meme news feed (once it is here, it is widely known):")
    try:
        for e in feed_entries(fetch("https://knowyourmeme.com/newsfeed.rss"))[:12]:
            lines.append(f"- {e['title']}")
    except Exception as err:
        lines.append(f"- (failed: {err})")
    lines.append("CoinGecko trending coins (already running):")
    try:
        data = json.loads(fetch("https://api.coingecko.com/api/v3/search/trending"))
        lines.append("  " + ", ".join(f"{c['item']['name']} (${c['item']['symbol']})" for c in data.get("coins", [])[:15]))
    except Exception as err:
        lines.append(f"- (failed: {err})")
    return lines


SECTIONS = {
    "tiktok": ("EARLY: TIKTOK TRENDS BY FIRST-SEEN DATE", tiktok),
    "templates": ("EARLY: BRAND-NEW MEME TEMPLATES (IMGFLIP)", templates),
    "kym": ("EARLY: NEWEST KNOW YOUR MEME ENTRIES AND SUBMISSIONS", kym),
    "reddit": ("EARLY: REDDIT RISING AND NICHE", reddit),
    "x": ("EARLY: X TRENDS, FRESH AND FOREIGN", x_trends),
    "mints": ("EARLY: COIN NAMES BEING MINTED RIGHT NOW", mints),
    "crypto": ("EARLY: CRYPTO-INDUSTRY NEWS, LAST 24H (deals and launches get minted)", crypto_news),
    "markets": ("EARLY: NEWLY OPENED PREDICTION MARKETS", markets),
    "mainstream": ("LAGGING: ALREADY MAINSTREAM (only to recognise what is late)", mainstream),
}


def run(name: str) -> str:
    title, fn = SECTIONS[name]
    try:
        body = "\n".join(fn())
    except Exception as err:
        body = f"(source failed: {type(err).__name__}: {err})"
    return f"===== {title} =====\n{body}\n"


def main() -> None:
    unknown = [a for a in sys.argv[1:] if a not in SECTIONS]
    if unknown:
        sys.exit(f"Unknown section(s): {', '.join(unknown)}. Choose from: {', '.join(SECTIONS)}")
    wanted = sys.argv[1:] or list(SECTIONS)
    print(f"Meme Radar pulse, {NOW:%Y-%m-%d %H:%M} UTC\n")
    with ThreadPoolExecutor(max_workers=len(wanted)) as pool:
        for block in pool.map(run, wanted):
            print(block)


if __name__ == "__main__":
    main()
