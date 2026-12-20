import html
import json
import os
import re

import feedparser
import requests
from deep_translator import GoogleTranslator

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ.get("CHANNEL", "@your_channel_name")  # e.g. @absport

# name -> RSS feed URL. Test each one in your browser; remove any that fail.
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports": "https://www.skysports.com/rss/12040",
    "ESPN": "https://www.espn.com/espn/rss/soccer/news",
    # Add more here as you find working RSS links:
    # "GOAL": "https://...",
}

MAX_PER_FEED = 3      # newest items checked per feed on each run
MAX_PER_RUN = 6       # hard cap on posts per run, avoids flooding the channel
SEEN_FILE = "seen.json"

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
    if not text:
        return ""
    try:
        return translator.translate(text[:4500])
    except Exception as e:
        print("translate failed:", e)
        return ""


def post(text):
    r = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        data={"chat_id": CHANNEL, "text": text[:4096], "disable_web_page_preview": "false"},
        timeout=30,
    )
    print(r.status_code, r.text[:120])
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
            summary_am = to_amharic(summary)
            if not title_am:
                continue  # skip rather than post untranslated text

            text = f"⚽ {title_am}\n\n"
            if summary_am:
                text += f"{summary_am}\n\n"
            text += f"ምንጭ: {name}\n{link}"

            if post(text):
                seen.append(link)
                seen_set.add(link)
                posted += 1

    with open(SEEN_FILE, "w") as f:
        json.dump(seen[-2000:], f)


if __name__ == "__main__":
    main()
