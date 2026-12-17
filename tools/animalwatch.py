#!/usr/bin/env python3
"""Health and life news about FAMOUS animals, in their own language.

Built after Punch (11 Dec 2026). Punch, the Ichikawa City Zoo macaque who
clung to a stuffed orangutan, was one of 2026's biggest animal memes. His
zoo posted on X on 9 Dec that he had lost his appetite and was moved to the
backyard for tests (Japanese news from 05:46 UTC that day); on 10 Dec it
reported suspected balantidiasis; on 11 Dec he died, announced around 08:00
UTC. $Punch (pump.fun, February) sat at about $300-570k while he was sick
and jumped to about $5.4M within the hour of the death news. Seven scans
across those three days never mentioned him: the sickness was only in
Japanese news, and the English news came after the coin had already run.

This tool searches Google News (in each animal's own language AND English)
for a list of famous animals, keeps the last N hours, and flags headlines
with health or life-event words (sick, hospital, surgery, died, missing,
moved, birthday, baby). Any flagged line about a famous animal is a lead:
its old coin can wake up (a second wave) and new coins get minted.

Free (Google News RSS). Standard library only.

Usage:
    python3 tools/animalwatch.py [--hours 36] [--add "Name|native name|lang"]
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import html
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

# name, native-language search, language code. Keep this list growing: add
# every animal that ever had a coin over $1M or a scan item scored 6+.
ANIMALS = [
    ("Punch (Ichikawa macaque)", "パンチくん 市川市動植物園", "ja"),
    ("Pablito (Irapuato spider monkey)", "Pablito mono araña", "es"),
    ("Moo Deng (pygmy hippo)", "หมูเด้ง", "th"),
    ("Jao Jiu (Moo Deng's niece)", "เจ้าจิ๋ว ฮิปโป", "th"),
    ("Suzy / Moo Cha Su (hippo)", "หมูชาซู", "th"),
    ("Khao Kheow zoo hippos", "สวนสัตว์เปิดเขาเขียว ฮิปโป", "th"),
    ("Pesto (king penguin)", "Pesto penguin", "en"),
    ("Fiona (Cincinnati hippo)", "Fiona hippo Cincinnati", "en"),
    ("Hua Hua (giant panda)", "花花 大熊猫", "zh"),
    ("He Hua / Hehua (panda)", "和花 大熊猫", "zh"),
    ("Fu Bao (giant panda)", "푸바오", "ko"),
    ("Xiang Xiang (giant panda)", "シャンシャン パンダ", "ja"),
    ("Pan Baobao (fat leopard)", "胖宝宝 豹", "zh"),
    ("Haggis (Edinburgh pygmy hippo)", "Haggis pygmy hippo", "en"),
    ("Peanut the squirrel successors", "Peanut squirrel", "en"),
    ("Neiro / Kabosu's family (Shiba)", "かぼすちゃん ネイロ", "ja"),
    ("Chill guy / famous internet dogs", "famous dog dies viral", "en"),
]
EVENT = re.compile(
    r"sick|ill\b|illness|hospital|surgery|vet\b|treatment|injur|dies|died|death|dead|passed away|euthan|"
    r"missing|escaped|stolen|rescued|moved|transfer|pregnan|gives birth|baby|birthday|named|"
    r"体調|食欲不振|治療|入院|手術|死|亡く|逝去|行方不明|脱走|移動|出産|誕生|赤ちゃん|"
    r"ป่วย|รักษา|ตาย|เสียชีวิต|จากไป|หาย|ผ่าตัด|คลอด|ลูก|"
    r"生病|治疗|去世|死亡|离世|失踪|出生|宝宝|"
    r"아프|치료|사망|죽|출산|아기",
    re.I)
REGION = {"ja": ("ja", "JP"), "th": ("th", "TH"), "zh": ("zh-CN", "CN"), "ko": ("ko", "KR"), "en": ("en-US", "US"), "es": ("es-419", "MX"),
          "pt": ("pt-BR", "BR")}
# After a famous animal dies or fades, the internet looks for "the next one"
# (Pablito, "el Punch mexicano", 12 Dec 2026, one day after Punch died). Search
# for successors of every animal here in several languages; a new animal
# called "the new <name>" is a sequel to a proven giant.
SUCCESSOR_OF = ["Punch", "Moo Deng", "Pesto", "Fiona", "Peanut"]
SUCCESSOR_QUERIES = [
    ('"nuevo {n}" OR "{n} mexicano" OR "sucesor de {n}"', "es"),
    ('"new {n}" OR "next {n}" OR "{n} 2.0" OR "successor to {n}"', "en"),
    ('"novo {n}" OR "{n} brasileiro"', "pt"),
]
NOW = dt.datetime.now(dt.timezone.utc)


def news(query: str, lang: str, hours: float) -> list[tuple[dt.datetime, str, str]]:
    hl, gl = REGION.get(lang, ("en-US", "US"))
    days = max(1, int(hours // 24) + 1)
    url = ("https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f"{query} when:{days}d", "hl": hl, "gl": gl, "ceid": f"{gl}:{hl.split('-')[0]}"}))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            xml = resp.read().decode("utf-8", "ignore")
    except Exception:
        return []
    out = []
    for title, link, date in re.findall(r"<item>.*?<title>(.*?)</title>.*?<link>(.*?)</link>.*?<pubDate>(.*?)</pubDate>",
                                        xml, re.S):
        try:
            when = email.utils.parsedate_to_datetime(date)
        except (TypeError, ValueError):
            continue
        if (NOW - when).total_seconds() <= hours * 3600:
            out.append((when, html.unescape(title), link))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=36)
    ap.add_argument("--add", action="append", default=[], help='"Name|native search|lang" (repeatable)')
    args = ap.parse_args()
    animals = ANIMALS + [tuple(a.split("|")) for a in args.add if a.count("|") == 2]
    jobs = []
    for name, native, lang in animals:
        jobs.append((name, native, lang))
        english = name.split(" (")[0].split(" / ")[0]
        if lang != "en":
            jobs.append((name, english + " " + name.split("(")[-1].rstrip(")").split()[-1], "en"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda j: (j[0], news(j[1], j[2], args.hours)), jobs))

    names = {}
    for name, native, _ in animals:
        english = [w.strip() for w in name.split(" (")[0].split("/") if w.strip()]
        names[name] = [n.lower() for n in english + [native.split()[0]]]
    per: dict[str, list] = {}
    for name, items in results:
        # keep only headlines that actually name the animal
        per.setdefault(name, []).extend(i for i in items if any(n in i[1].lower() for n in names[name]))
    print(f"## Famous animals, last {args.hours:.0f}h (own-language news + English)")
    print("A health or life event (sick, hospital, died, missing, moved, baby, birthday) for a famous animal is a "
          "lead: the old coin wakes up and new ones get minted (Punch, 11 Dec). Coin-check the name in every "
          "spelling; sick = alert now, do not wait for the English news.")
    quiet = []
    for name, items in per.items():
        seen, flagged, total = set(), [], 0
        for when, title, link in sorted(items, reverse=True):
            key = re.sub(r"\W", "", title)[:40]
            if key in seen:
                continue
            seen.add(key)
            total += 1
            if EVENT.search(title):
                flagged.append((when, title, link))
        if flagged:
            print(f"\n### {name}: {len(flagged)} event headlines ({total} in total)")
            for when, title, link in flagged[:6]:
                age = (NOW - when).total_seconds() / 3600
                print(f"- {age:.0f}h ago: {' '.join(title.split())[:150]} :: {link[:120]}")
        else:
            quiet.append(f"{name} ({total})")
    print("\nNo event headlines: " + (", ".join(quiet) if quiet else "none"))

    # Successors: a new animal billed as "the new Punch" is the next lead.
    sjobs = [(n, q.format(n=n), lang) for n in SUCCESSOR_OF for q, lang in SUCCESSOR_QUERIES]
    with ThreadPoolExecutor(max_workers=8) as pool:
        sres = list(pool.map(lambda j: (j[0], news(j[1], j[2], args.hours * 2)), sjobs))
    print("\n## Successors ('the new Punch', 'el Punch mexicano', ...), last "
          f"{args.hours * 2:.0f}h. A new animal billed as the next famous one is a sequel to a proven giant "
          "(Pablito, 12 Dec): find its name, coin-check it, score 7+ while coins are tiny.")
    shown, seen = 0, set()
    for n, items in sres:
        for when, title, link in sorted(items, reverse=True):
            low = title.lower()
            if n.lower() not in low or not re.search(r"nuevo|new|next|mexican|sucesor|successor|novo|2\.0|reborn|otro|another", low):
                continue
            key = re.sub(r"\W", "", title)[:40]
            if key in seen:
                continue
            seen.add(key)
            age = (NOW - when).total_seconds() / 3600
            print(f"- [{n}] {age:.0f}h ago: {' '.join(title.split())[:150]} :: {link[:120]}")
            shown += 1
            if shown >= 12:
                break
    if not shown:
        print("(none)")


if __name__ == "__main__":
    main()
