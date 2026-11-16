#!/usr/bin/env python3
"""Read public X (Twitter) posts without logging in.

X search and timelines need a login, but single public posts can be read
through X's own embed service, the one websites use to show a post. That is
enough for Meme Radar, because almost every new memecoin links the X post
that started it. Reading that post (and the post it quotes) tells you what
the meme actually is, hours before any article exists.

Usage:
    python3 tools/xpost.py https://x.com/someone/status/1234567890
    python3 tools/xpost.py --coin solana <pair or token address>

The second form looks up the coin on DexScreener, finds the X links its
creators attached, and reads every linked post.

Only uses the Python standard library.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
STATUS = re.compile(r"(?:x|twitter)\.com/([A-Za-z0-9_]+)/status(?:es)?/(\d+)")


def get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def read(tweet_id: str) -> dict | None:
    """Return the post as a dict, or None if it is deleted, private or blocked."""
    try:
        data = get_json(f"https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&token=a&lang=en")
    except Exception:
        return None
    return data if isinstance(data, dict) and data.get("id_str") else None


def describe(post: dict, indent: str = "") -> list[str]:
    user = post.get("user", {})
    text = re.sub(r"\s+", " ", post.get("text", "")).strip()
    media = [m.get("expanded_url", "") for m in post.get("entities", {}).get("media", [])]
    photos = [p.get("url", "") for p in post.get("photos", [])] or media
    lines = [f"{indent}@{user.get('screen_name', '?')} ({user.get('name', '')}), {post.get('created_at', '')[:16]}Z, "
             f"{post.get('favorite_count', 0):,} likes, {post.get('conversation_count', 0):,} replies: \"{text}\""]
    if post.get("video"):
        lines.append(f"{indent}  has a video")
    if photos:
        lines.append(f"{indent}  image: {photos[0]}")
    lines.append(f"{indent}  link: https://x.com/{user.get('screen_name', 'i')}/status/{post.get('id_str')}")
    quoted = post.get("quoted_tweet")
    if quoted:
        lines.append(f"{indent}  quoting:")
        lines += describe(quoted, indent + "    ")
    parent = post.get("parent")
    if parent:
        lines.append(f"{indent}  replying to:")
        lines += describe(parent, indent + "    ")
    return lines


def coin_links(chain: str, address: str) -> list[str]:
    """X links a coin's creators attached on DexScreener (pair or token address)."""
    urls: list[str] = []
    for endpoint in (f"latest/dex/pairs/{chain}/{address}", f"tokens/v1/{chain}/{address}"):
        try:
            data = get_json("https://api.dexscreener.com/" + endpoint)
        except Exception:
            continue
        pairs = data.get("pairs") if isinstance(data, dict) else data
        for pair in pairs or []:
            info = pair.get("info") or {}
            for item in (info.get("socials") or []) + (info.get("websites") or []):
                url = item.get("url", "")
                if url and url not in urls:
                    urls.append(url)
        if urls:
            break
    return urls


def report(urls: list[str]) -> list[str]:
    lines: list[str] = []
    for url in urls:
        match = STATUS.search(url)
        if not match:
            lines.append(f"(not a single post, cannot be read here: {url})")
            continue
        post = read(match.group(2))
        lines += describe(post) if post else [f"(post unavailable: {url})"]
    return lines


def main() -> None:
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    if args[0] == "--coin" and len(args) >= 3:
        links = coin_links(args[1], args[2])
        if not links:
            print("The coin has no links attached.")
            return
        print("\n".join(report(links)))
    else:
        print("\n".join(report(args)))


if __name__ == "__main__":
    main()
