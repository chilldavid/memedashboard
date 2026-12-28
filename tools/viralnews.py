#!/usr/bin/env python3
"""News headlines ABOUT a post going viral, in many languages, ranked by size.

Built after So (総), the Soja mayor's cat (22 Dec 2026). The mayor of Soja,
Japan, posted a rescued kitten on 16 Dec asking for an adopter; the replies
said the kitten had chosen him, and it reached tens of millions of views.
Japanese TV news ran "総社市長SNS大バズり「7590万」再生". On 20 Dec he kept
the cat, Jiji Press said it would be his "secretary", and the $総 coin
(pump.fun, 20 Dec 09:33 UTC) sat at $35-75k for a day and a half. Seven scans
never listed it; it went about 10x overnight to $340k and was first listed
at $242k.

Local news writes a headline the moment a post goes viral, often with the
number in it (7590万再生, 45万いいね, 1억 뷰, 3 million views). This tool
searches Google News in Japanese, Chinese, Korean, Thai, Vietnamese,
Spanish, Portuguese and English for those virality words, keeps the last N
hours, pulls out the biggest number in each headline and ranks them.
Headlines about animals, kids' reactions, officials and odd jobs are flagged:
those are the stories that get coins.

Free (Google News RSS). Standard library only.

Usage:
    python3 tools/viralnews.py [--hours 36] [--min 1000000]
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

# (language, query). Each query is a virality phrase local news uses.
QUERIES = [
    ("ja", "バズ 再生"), ("ja", "大バズり"), ("ja", "万再生"), ("ja", "万いいね"), ("ja", "SNSで話題 動画"),
    ("ja", "反響 投稿 万"), ("ja", "ネット騒然"), ("ja", "かわいすぎる 話題"),
    ("zh", "刷屏"), ("zh", "爆红 视频"), ("zh", "走红 网络"), ("zh", "热搜 萌"), ("zh", "播放量 破亿"),
    ("zh-TW", "爆紅 影片"), ("zh-TW", "網友瘋傳"),
    ("ko", "조회수 화제"), ("ko", "만뷰 영상"), ("ko", "온라인 화제 영상"),
    ("th", "ไวรัล คลิป"), ("th", "ยอดวิว ล้าน"),
    ("vi", "gây sốt mạng xã hội"), ("vi", "triệu lượt xem"),
    ("es", "se vuelve viral millones de vistas"), ("es", "video viral"),
    ("pt", "viraliza milhões de visualizações"),
    ("en", "goes viral million views"), ("en", "viral video internet obsessed"), ("en", "viral TikTok millions"),
    # A famous person gets a pet (Pope Leo's puppy Max, 27 Dec 2026: Italian TV first, English 10 hours later).
    ("en", "new puppy named"), ("en", "adopts dog named"), ("en", "new cat named"), ("en", "internet is delighted"),
    ("it", "nuovo cane si chiama"), ("it", "cucciolo regalo"), ("it", "gatto si chiama"),
    ("es", "nuevo perro llamado"), ("es", "perrito regalo"), ("pt", "novo cachorro chamado"),
    ("fr", "nouveau chien nommé"), ("fr", "chiot offert"), ("de", "neuer Hund namens"), ("de", "Welpe geschenkt"),
    ("ja", "新しい犬 名前"), ("ja", "愛犬 公開"), ("zh", "新宠物 取名"), ("ko", "반려견 이름 공개"),
]
FAMOUS = re.compile(
    r"pope|papa|pontefice|vatican|vaticano|president|presidente|präsident|king|re carlo|rey|roi|könig|queen|prince|"
    r"princess|prime minister|premier|primo ministro|trump|musk|elon|obama|biden|vance|putin|zelensk|macron|meloni|"
    r"milei|taylor swift|kardashian|beyonc|ronaldo|messi|mrbeast|"
    r"教皇|大統領|首相|天皇|総理|主席|总统|국왕|대통령",
    re.I)
REGION = {"it": ("it", "IT"), "fr": ("fr", "FR"), "de": ("de", "DE"), "ja": ("ja", "JP"), "zh": ("zh-CN", "CN"), "zh-TW": ("zh-TW", "TW"), "ko": ("ko", "KR"),
          "th": ("th", "TH"), "vi": ("vi", "VN"), "es": ("es-419", "MX"), "pt": ("pt-BR", "BR"),
          "en": ("en-US", "US")}
# What tends to become a coin: animals, kids, officials, odd characters.
COINABLE = re.compile(
    r"猫|ねこ|ネコ|犬|いぬ|イヌ|子猫|子犬|パンダ|サル|猿|ペンギン|カピバラ|動物|市長|町長|知事|駅長|社長|赤ちゃん|"
    r"猫咪|小猫|狗|熊猫|猴|萌宠|市长|局长|宝宝|"
    r"고양이|강아지|판다|원숭이|시장|아기|"
    r"แมว|หมา|ฮิปโป|ลิง|"
    r"mèo|chó|"
    r"cat\b|kitten|dog\b|puppy|panda|monkey|penguin|capybara|hippo|raccoon|animal|mayor|governor|baby|toddler|kid\b|"
    r"gato|perro|perrito|mono|alcalde|bebé|cachorro|"
    r"cane|cagnolin|cucciol|gatto|gattin|sindaco|chien|chiot|chat\b|chaton|maire|hund|welpe|katze|kätzchen|bürgermeister",
    re.I)
NOT_ANIMAL = re.compile(r"猫眼|熊猫烧香|cat\s*5|catholic", re.I)  # 猫眼 = a box-office data site
NOW = dt.datetime.now(dt.timezone.utc)
# Number words: 万 = 10,000, 億/亿/억 = 100,000,000, 만 = 10,000, ล้าน = 1,000,000.
UNITS = [(r"億|亿|억", 1e8), (r"万|萬|만", 1e4), (r"ล้าน|triệu|millones|milhões|million|mn\b|m\b", 1e6),
         (r"千|천|mil\b|thousand|k\b", 1e3), (r"billion|bn\b", 1e9)]
NUM = re.compile(r"(\d[\d,，.]*)\s*(億|亿|억|万|萬|만|ล้าน|triệu|millones|milhões|million|mn\b|m\b|千|천|thousand|k\b|billion|bn\b)?",
                 re.I)


def to_ascii(text: str) -> str:
    return text.translate({c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)})  # full-width digits -> ASCII


def biggest(title: str) -> float:
    best = 0.0
    for raw, unit in NUM.findall(to_ascii(title)):
        try:
            value = float(raw.replace(",", "").replace("，", ""))
        except ValueError:
            continue
        mult = 1.0
        for pattern, m in UNITS:
            if unit and re.fullmatch(pattern, unit, re.I):
                mult = m
                break
        if not unit and (1900 <= value <= 2100 or value < 1000):
            continue  # a year or a small count, not a view number
        best = max(best, value * mult)
    return best


def news(lang: str, query: str, hours: float) -> list[tuple[dt.datetime, str, str, str]]:
    hl, gl = REGION[lang]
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
            out.append((when, " ".join(html.unescape(title).split()), link, lang))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=36)
    ap.add_argument("--min", type=float, default=1_000_000, help="smallest view/like number to rank")
    args = ap.parse_args()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda q: news(q[0], q[1], args.hours), QUERIES))
    seen, rows = set(), []
    for items in results:
        for when, title, link, lang in items:
            story = re.split(r" - [^-]+$", title)[0]  # drop the outlet name
            key = re.sub(r"\W", "", story)[:30]
            if key in seen:
                continue
            seen.add(key)
            coinable = bool(COINABLE.search(NOT_ANIMAL.sub("", story)))
            rows.append((biggest(story), coinable, when, story, link, lang))

    print(f"## Viral-post news, last {args.hours:.0f}h ({len(rows)} headlines in {len(REGION)} languages)")
    print("Local news reports a post going viral before the West sees it (So, the Soja mayor's cat, 22 Dec: "
          "'7590万再生' in Japanese TV news days before the coin ran). For every COINABLE line: translate it, "
          "find the original post, name the animal or person, and coin-check every spelling (native script, "
          "romanised, English, nickname). A coin already on the story under $100k is the find.")
    pets = sorted((r for r in rows if FAMOUS.search(r[3]) and COINABLE.search(NOT_ANIMAL.sub("", r[3]))),
                  key=lambda r: r[2], reverse=True)
    print("\n### A FAMOUS person and an animal in one headline (newest first)")
    print("Pope Leo's puppy Max (27 Dec): Italian TV at 17:30 UTC, coin at 20:17, English outlets overnight, coin "
          "about $8k -> $475k. A famous person's new pet with a NAME is a story on its own: list it the same scan, "
          "coin-check the pet's name plus '<person> dog/cat', and alert if a SAFE coin exists.")
    per_lang: dict[str, int] = {}
    shown = []
    for row in pets:  # at most 4 per language, so English does not hide the first local reports
        if per_lang.get(row[5], 0) < 4:
            per_lang[row[5]] = per_lang.get(row[5], 0) + 1
            shown.append(row)
    for size, coinable, when, story, link, lang in shown[:16]:
        age = (NOW - when).total_seconds() / 3600
        print(f"- ({lang}, {age:.0f}h ago): {story[:160]} :: {link[:110]}")
    if not pets:
        print("(none)")
    big = sorted((r for r in rows if r[0] >= args.min), key=lambda r: (not r[1], -r[0]))
    print(f"\n### Headlines with {args.min:,.0f}+ views or likes (COINABLE first)")
    for size, coinable, when, story, link, lang in big[:25]:
        age = (NOW - when).total_seconds() / 3600
        tag = " [COINABLE]" if coinable else ""
        print(f"- {size:,.0f}{tag} ({lang}, {age:.0f}h ago): {story[:160]} :: {link[:110]}")
    rest = sorted((r for r in rows if r[0] < args.min and r[1]), key=lambda r: r[2], reverse=True)
    print("\n### COINABLE viral headlines without a big number (newest first)")
    for size, coinable, when, story, link, lang in rest[:20]:
        age = (NOW - when).total_seconds() / 3600
        print(f"- ({lang}, {age:.0f}h ago): {story[:160]} :: {link[:110]}")


if __name__ == "__main__":
    main()
