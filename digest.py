"""Daily Cyber News: researches cybersecurity / IT / sysadmin news with Gemini
(Google Search grounding), writes it in easy English and sends it to Telegram.

Required environment variables (set as GitHub Secrets):
  GEMINI_API_KEY      - key from https://aistudio.google.com/apikey
  TELEGRAM_BOT_TOKEN  - token from @BotFather
  TELEGRAM_CHAT_ID    - your Telegram chat id
Optional:
  GEMINI_MODEL        - model name (default tries gemini-flash-latest, then gemini-2.5-flash)
"""

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google import genai
from google.genai import types

BRT = timezone(timedelta(hours=-3))
TODAY = datetime.now(BRT).strftime("%B %d, %Y")
TODAY_ISO = datetime.now(BRT).strftime("%Y-%m-%d")

PROMPT = f"""Today is {TODAY}. You are writing a daily tech news digest for Geovanni,
a Brazilian IT professional who is learning English.

1. RESEARCH: Use Google Search to find the most important news from the LAST 24-48 HOURS in:
 (a) Cybersecurity: new CVEs, actively exploited vulnerabilities, CISA KEV additions,
     breaches, ransomware, malware campaigns, important patches.
 (b) IT in general: big tech, cloud, AI infrastructure, outages, major product releases.
 (c) Sysadmin / DevOps: Linux, Windows Server, Active Directory, networking,
     virtualization, Kubernetes, Patch Tuesday, important open-source releases.
 Good sources: thehackernews.com, bleepingcomputer.com, securityweek.com,
 krebsonsecurity.com, cisa.gov, nvd.nist.gov, theregister.com, arstechnica.com.
 Pick 4-6 stories for Cybersecurity and 2-4 each for IT and Sysadmin. Skip duplicates and fluff.
 Only report facts you found in search results. Never invent CVE numbers or versions.

2. WRITE in EASY, SIMPLE ENGLISH: short sentences, common words, no idioms.
 For EVERY story: a short title, what happened (2-3 sentences), why it matters,
 and what to do (e.g. "update to version X") when relevant.
 EXPLAIN EVERY technical term. For each CVE give: the CVE ID, the affected software,
 what that software is used for (one simple sentence), the type of flaw in plain words
 (e.g. "remote code execution = an attacker can run their own commands on your computer
 over the network"), the CVSS score if known (explain CVSS once), and whether it is exploited.
 Also briefly explain any software, company, protocol or acronym a beginner may not know.
 End each story with "Source: <site name>" (site name only, no redirect links).
 Finish with a "WORD OF THE DAY" section: one useful English tech word, its meaning,
 an example sentence and the Portuguese translation.

FORMAT: plain text only. Do NOT use Markdown (no **, no #, no tables).
Start with "Daily Cyber News - {TODAY}", then the sections
"🔐 CYBERSECURITY", "💻 IT NEWS", "🛠️ SYSADMIN", "📚 WORD OF THE DAY".
Separate stories with a blank line. Output only the digest, nothing else.
"""


def generate_digest() -> str:
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    models = [m for m in [os.getenv("GEMINI_MODEL")] if m] or ["gemini-flash-latest", "gemini-2.5-flash"]
    config = types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.4,
    )
    last_error = None
    for model in models:
        for attempt in range(1, 4):
            try:
                print(f"Generating with {model} (attempt {attempt})...")
                resp = client.models.generate_content(model=model, contents=PROMPT, config=config)
                text = (resp.text or "").strip()
                if len(text) > 300:
                    return text.replace("**", "")
                last_error = RuntimeError("Empty or too short response")
            except Exception as e:  # noqa: BLE001
                last_error = e
                print(f"  failed: {e}")
            time.sleep(10 * attempt)
    raise RuntimeError(f"Could not generate digest: {last_error}")


def split_message(text: str, limit: int = 3900) -> list[str]:
    chunks, current = [], ""
    for para in text.split("\n\n"):
        while len(para) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(para[:limit])
            para = para[limit:]
        if len(current) + len(para) + 2 > limit:
            chunks.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    return [c for c in chunks if c.strip()]


def send_telegram(text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    chunks = split_message(text)
    for i, chunk in enumerate(chunks, 1):
        body = json.dumps({"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            if not json.load(r).get("ok"):
                raise RuntimeError(f"Telegram error on chunk {i}")
        time.sleep(0.7)
    print(f"Sent {len(chunks)} message(s) to Telegram.")


def main() -> int:
    try:
        digest = generate_digest()
    except Exception as e:  # noqa: BLE001
        send_telegram(f"⚠️ Daily Cyber News failed today ({TODAY}).\nError: {e}")
        return 1
    out = Path("digests") / f"digest-{TODAY_ISO}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(digest + "\n", encoding="utf-8")
    print(f"Saved {out}")
    send_telegram(digest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
