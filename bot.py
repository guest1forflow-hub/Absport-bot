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
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

# Models are tried in this order. If one stops working, change the names here
# (see the model list at aistudio.google.com).
GEMINI_MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
    "gemini-2.5-flash-lite",
]

# name -> RSS feed URL. Test each one in your browser; remove any that fail.
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports": "https://www.skysports.com/rss/12040",
    "ESPN": "https://www.espn.com/espn/rss/soccer/news",
    # Add more here as you find working RSS links:
    # "GOAL": "https://...",
}

MAX_PER_FEED = 2          # newest items checked per feed on each run
MAX_PER_RUN = 4           # hard cap on posts per run
SEEN_FILE = "seen.json"
PAUSE_BETWEEN_CALLS = 7   # seconds; keeps us under the free-tier per-minute limit
RETRIES = 3
SEP = "|||"

PROMPT = (
    "You are a sports news translator for an Amharic Telegram channel.\n"
    "Translate the news below into natural, clear Amharic (Ge'ez script).\n"
    "Rules:\n"
    "- Keep player, club, coach and competition names recognisable; you may "
    "write them in Amharic script, but do not change or invent any facts.\n"
    "- Do not add anything that is not in the text.\n"
    f"- The input has two parts separated by {SEP}. Return exactly two parts "
    f"separated by {SEP}: the translated headline, then the translated summary.\n"
    "- Output only the translation, nothing else.\n\n"
)

fallback_translator = GoogleTranslator(source="auto", target="am")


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


def gemini_translate(title, summary):
    """Returns (title_am, summary_am) or None if Gemini is unavailable."""
    if not GEMINI_API_KEY:
        return None
    body = {"contents": [{"parts": [{"text": PROMPT + f"{title}\n{SEP}\n{summary}"}]}]}

    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(1, RETRIES + 1):
            time.sleep(PAUSE_BETWEEN_CALLS)
            try:
                r = requests.post(
                    url,
                    headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
                    json=body,
                    timeout=60,
                )
                if r.status_code == 200:
                    text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    if SEP in text:
                        t, s = text.split(SEP, 1)
                        return t.strip(), s.strip()
                    return text, ""
                print(f"gemini {model} status {r.status_code} (try {attempt}/{RETRIES}):", r.text[:200])
                if r.status_code == 404:
                    break  # model name not available, go to the next model
                time.sleep(15 * attempt)
            except Exception as e:
                print(f"gemini error (try {attempt}/{RETRIES}):", str(e)[:150])
                time.sleep(10 * attempt)
    return None


def google_translate(text):
    """Backup only: unofficial free Google Translate, easily rate-limited."""
    if not text:
        return ""
    time.sleep(3)
    try:
        return fallback_translator.translate(text[:4500]) or ""
    except Exception as e:
        print("backup translate failed:", str(e)[:150])
        return ""


def to_amharic(title, summary):
    result = gemini_translate(title, summary)
    if result and result[0]:
        return result
    print("using backup translator")
    return google_translate(title), google_translate(summary)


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
            title_am, summary_am = to_amharic(title, summary)
            if not title_am:
                print("skipping (no translation):", title[:60])
                continue  # skip rather than post untranslated text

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
