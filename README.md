# Meme Radar

A private dashboard that shows, three times a day, what is happening on the
internet and in the world that could become a memecoin.

**Dashboard:** https://claude.ai/artifact/P7rWUqwpqLkjWtncJQCoS2

## How it works

1. A scheduled task on Claude Code starts a fresh session at 07:46, 13:46 and
   19:46 Amsterdam time, so each scan is ready by 08:00, 14:00 and 20:00.
2. That session follows `SCAN_PLAYBOOK.md`. It collects raw signals with
   `tools/pulse.py`, researches the interesting ones on the web, and checks
   for existing coins with `tools/coincheck.py`.
3. It writes the result into the dashboard's database. The page updates by
   itself. Nothing needs to be deployed.

## Files

| File | What it is |
| --- | --- |
| `index.html` | The dashboard page. Published as a Claude artifact. |
| `SCAN_PLAYBOOK.md` | The instructions every scan follows. Edit this to change what the scans look for. |
| `tools/runners.py` | The fastest signal: coins under 72 hours old that already trade over $50k a day, grouped by name, with DexScreener links and PvP flags. Each scan works backwards from these to the meme behind them. `--quick` reads only the 1h and 6h lists, for the hourly quick checks. |
| `tools/follow.py` | **The follower.** Between scans it checks, every few minutes, all coins of the last 7 days, searches for a launch on every story without a coin, and reads fresh Solana coins with real buyers plus the post they link (Jupiter). Also keeps the scoreboard. Free. Built after the audit of 30 Dec 2026. |
| `tools/ctnews.py` | Crypto and AI Twitter in real time: latest posts of the loudest breaking-news accounts, and the names several of them mention (a new group, product or slogan is a likely ticker). About 10 credits. |
| `tools/xformats.py` | Rising meme formats on X ("How I see every ___"): searches common caption openers and lists the ones several accounts posted in the last 18 hours, plus new repeated openings. About 30 credits. |
| `tools/commentmemes.py` | Comment memes (a word people paste under random posts, like "Washington"): finds "why is everyone commenting X" videos and posts, then checks each word with a second TikTok search. About 40 credits. |
| `tools/animalwatch.py` | Famous animals (Punch, Moo Deng, pandas, ...): own-language and English news for each, flagging sickness, death, moves, babies and birthdays. Free. |
| `tools/viralnews.py` | News headlines about a post going viral, in 12 languages, ranked by the view count in the headline, plus every headline with a famous person and an animal (a new pet). Built after the Soja mayor's cat and the Pope's dog. Free. |
| `tools/blowups.py` | TikTok videos whose creators say they just blew up ("why is this blowing up"), with their plain-word hashtags. Catches fresh formats that share no sound. Built after Grapes in mouth. About 8 credits. |
| `tools/upcoming.py` | Talk about things that are about to happen (a reveal, a mascot, a name, a launch) on X in Chinese, English, Japanese and Korean, including Chinese crypto X's "new hot topic" posts. About 25 credits. |
| `tools/safety.py` | Strict coin check used by `coincheck.py` and `runners.py`: SAFE only if launched on an approved launchpad (pump.fun, stonk.fun, four.meme, Flap, Long, Pons) or with locked liquidity, with no honeypot signs and real liquidity in the launchpad's own pool. |
| `tools/xpost.py` | Reads public X posts without logging in (through X's embed service). Given a coin, it reads the X posts the coin's creators linked, which usually show the meme itself. `runners.py` uses it for every fresh coin. |
| `tools/social.py` | Searches TikTok (recent videos, plays, how many accounts) and X (earliest posts) through ScrapeCreators. Paid, about 1 credit per search; capped at 25 per scan. The key lives on the cloud environment, not in the code. |
| `tools/spread.py` | **The core signal.** Finds topics that many different TikTok accounts are posting about with high engagement (big accounts over 100k plays, fresh posts, X accounts), checks whether the topic is new or an old category, and whether a coin exists. About 35 credits per run. |
| `tools/sounds.py` | Finds TikTok sounds under 3 weeks old that are spreading fast (videos per day), plus hashtags many accounts share. Catches audio trends like Huss. About 8 credits per run. |
| `tools/pulse.py` | Collects raw signals into one text digest, earliest sources first: TikTok trends by first-seen date, coin names being minted right now, newly opened prediction markets, new meme templates, Know Your Meme submissions, rising Reddit posts and foreign X trends. Mainstream sources come last and only show what is already late. |
| `tools/shorts.py` | Stand-in for TikTok. Measures a meme on YouTube, where TikTok memes get reposted: real age, recent uploads, and how many different channels made a version. |
| `tools/coincheck.py` | Looks up whether a meme already has a coin, and how big and old it is. |
| `tools/name_watch.py` | Live watch for a zoo animal's name reveal: reads the zoo's Facebook and Instagram every minute (taking turns) and new Solana coins, and stops at the first matching post or coin. Used for the Cincinnati giraffe calf on 25 Nov 2026. |
| `tools/reveal_watch.py` | The same idea for the Khao Kheow baby hippo (19 Nov 2026). |

## Using the dashboard

- **Signals** shows one scan. Pick an older scan with the buttons at the top.
- At most 10 stories are on top. **The rest of this scan** and **Waiting for a coin** are folded lists below them; both are still followed in the background.
- **Scoreboard** shows what every alerted coin did afterwards, good or bad.
- **Early finds** come first: young stories with a small coin. Each says how old it is and how strong the evidence is. **Already on the radar** lists the well-known ones for context.
- The big number is meme potential from 1 to 10. It is not a price forecast.
- The coloured bar shows how far along the hype is: seed, rising, peaking, fading.
- The coin label says whether someone has already made a coin for it.
- **Star** something and every later scan will check on it and report changes.
- **Catalysts** is a calendar of upcoming events that could spark a meme.

## Running the tools yourself

Both tools only need Python 3. Nothing to install.

```bash
python3 tools/pulse.py
```

```bash
python3 tools/coincheck.py "chill guy" "moo deng"
```

## Changing things

- To change what scans look for or how they score, edit `SCAN_PLAYBOOK.md`.
- To change the scan times, ask Claude to update the "Meme Radar scan"
  scheduled task.
- To change the page, edit `index.html` and ask Claude to publish it to the
  same artifact link.

## A word of caution

Most memecoins go to zero, and a coin sharing a meme's name is often a
copycat or a scam. The dashboard finds memes. It does not tell you what to buy.

## Where the scans get their instructions

Scheduled scans cannot open this GitHub repository. So the playbook and the
tools are also stored in the dashboard's database, in the `config`
collection (one document per file, with `path` and `text`). Each scan
downloads them from there before it starts.

**After changing `SCAN_PLAYBOOK.md` or anything in `tools/`, ask Claude to
copy the new versions into the dashboard's `config` collection**, or the
scans keep using the old ones.

