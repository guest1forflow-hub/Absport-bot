import html
import json
import os
import re
import time

import feedparser
import requests
from deep_translator import GoogleTranslator

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ.get("CHANNEL", "@your_channel_name")  # e.g. @Ab_Sport_News

# name -> RSS feed URL. Test each one in your browser; remove any that fail.
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports": "https://www.skysports.com/rss/12040",
    "ESPN": "https://www.espn.com/espn/rss/soccer/news",
    # Add more here as you find working RSS links:
    # "GOAL": "https://...",
}

MAX_PER_FEED = 2          # newest items checked per feed on each run
MAX_PER_RUN = 4           # hard cap on posts per run, avoids flooding and rate limits
SEEN_FILE = "seen.json"
PAUSE_BETWEEN_CALLS = 3   # seconds to wait before each translation call
RETRIES = 3

translator = GoogleTranslator(source="auto", target="am")


def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE) as f:
            return json.load(f)
    return []


def clean(text):
    text = re.sub(r"<[^>]+>", "", text or "")
    return html.unescape(text).strip()


def first_sentences(text, n=2):
    parts = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(parts[:n])


def to_amharic(text):
    """Translate with a pause before each call and retries with growing waits."""
    if not text:
        return ""
    for attempt in range(1, RETRIES + 1):
        time.sleep(PAUSE_BETWEEN_CALLS)
        try:
            result = translator.translate(text[:4500])
            if result:
                return result
        except Exception as e:
            print(f"translate failed (try {attempt}/{RETRIES}):", str(e)[:150])
            time.sleep(10 * attempt)  # wait 10s, 20s, 30s before retrying
    return ""


def post(text):
    r = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        data={"chat_id": CHANNEL, "text": text[:4096]},
        timeout=30,
    )
    print("telegram:", r.status_code, r.text[:150])
    return r.ok


def main():
    seen = load_seen()
    seen_set = set(seen)
    posted = 0

    for name, url in FEEDS.items():
        if posted >= MAX_PER_RUN:
            break
        try:
            entries = feedparser.parse(url).entries[:MAX_PER_FEED]
            print(f"{name}: {len(entries)} items found")
        except Exception as e:
            print("feed failed:", name, e)
            continue

        for item in reversed(entries):  # oldest first
            if posted >= MAX_PER_RUN:
                break
            link = item.get("link")
            if not link or link in seen_set:
                continue

            title = clean(item.get("title"))
            summary = first_sentences(clean(item.get("summary")))
            title_am = to_amharic(title)
            if not title_am:
                print("skipping (no translation):", title[:60])
                continue  # skip rather than post untranslated text
            summary_am = to_amharic(summary)

            text = f"⚽ {title_am}\n\n"
            if summary_am:
                text += f"{summary_am}\n\n"
            text += f"ምንጭ: {name}\n{link}"

            if post(text):
                seen.append(link)
                seen_set.add(link)
                posted += 1

    print(f"done, posted {posted}")
    with open(SEEN_FILE, "w") as f:
        json.dump(seen[-2000:], f)


if __name__ == "__main__":
    main()
