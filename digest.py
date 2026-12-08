"""Daily Cyber News: researches cybersecurity / IT / sysadmin news with Gemini
(Google Search grounding), writes it in easy English and sends it to Telegram.

Required environment variables (set as GitHub Secrets):
  GEMINI_API_KEY      - key from https://aistudio.google.com/apikey
  TELEGRAM_BOT_TOKEN  - token from @BotFather
  TELEGRAM_CHAT_ID    - your Telegram chat id
Optional:
  GEMINI_MODEL           - primary model (default: gemini-3.5-flash-lite)
  GEMINI_FALLBACK_MODEL  - model tried if the primary one is missing/unavailable
                           (default: none; set it as a GitHub variable if wanted)
"""

import json
import logging
import os
import random
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google import genai
from google.genai import errors, types

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("daily-cyber-news")

DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_ATTEMPTS = 4            # per model
BASE_DELAY_SECONDS = 5      # exponential backoff: 5s, 10s, 20s (+ jitter)
REQUEST_TIMEOUT_MS = 180_000
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}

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


class ModelUnavailable(Exception):
    """The model does not exist or this key cannot use it (do not retry it)."""


def _call_with_retry(client: genai.Client, model: str, config: types.GenerateContentConfig) -> str:
    """Calls Gemini once per attempt, retrying only temporary failures."""
    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            log.info("Gemini request: model=%s attempt=%d/%d", model, attempt, MAX_ATTEMPTS)
            resp = client.models.generate_content(model=model, contents=PROMPT, config=config)
            text = (resp.text or "").strip()
            if len(text) > 300:
                log.info("Gemini OK: model=%s chars=%d", model, len(text))
                return text.replace("**", "")
            finish = resp.candidates[0].finish_reason if resp.candidates else "NO_CANDIDATES"
            feedback = getattr(resp, "prompt_feedback", None)
            last_error = RuntimeError(f"empty/short response (finish_reason={finish}, feedback={feedback})")
            log.warning("Gemini returned unusable output: %s", last_error)
        except errors.APIError as e:
            last_error = e
            log.error("Gemini API error: model=%s code=%s status=%s message=%s",
                      model, e.code, e.status, e.message)
            if e.code == 404:
                raise ModelUnavailable(f"{model}: {e.status} {e.message}") from e
            if e.code in (400, 401, 403):
                # bad request / invalid key / no permission: retrying will not help
                raise
            if e.code not in RETRYABLE_STATUS:
                raise
        except Exception as e:  # network errors, timeouts
            last_error = e
            log.error("Gemini request failed: model=%s error=%s: %s", model, type(e).__name__, e)

        if attempt < MAX_ATTEMPTS:
            delay = BASE_DELAY_SECONDS * 2 ** (attempt - 1) + random.uniform(0, 2)
            log.info("Retrying in %.1fs...", delay)
            time.sleep(delay)
    raise RuntimeError(f"{model} failed after {MAX_ATTEMPTS} attempts: {last_error}")


def generate_digest() -> str:
    client = genai.Client(
        api_key=os.environ["GEMINI_API_KEY"],
        http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
    )
    models = [os.getenv("GEMINI_MODEL") or DEFAULT_MODEL]
    if os.getenv("GEMINI_FALLBACK_MODEL"):
        models.append(os.environ["GEMINI_FALLBACK_MODEL"])
    config = types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.4,
    )
    last_error: Exception | None = None
    for model in models:
        try:
            return _call_with_retry(client, model, config)
        except ModelUnavailable as e:
            last_error = e
            log.error("Model not available, skipping: %s", e)
        except errors.APIError as e:
            last_error = e
            if e.code in (401, 403):
                break  # key problem: other models will fail the same way
        except Exception as e:
            last_error = e
    raise RuntimeError(f"Could not generate digest: {last_error}")


# ---------- Fallback: plain headlines from RSS when AI summarization fails ----------

FALLBACK_FEEDS = {
    "🔐 CYBERSECURITY": [
        "https://feeds.feedburner.com/TheHackersNews",
        "https://www.bleepingcomputer.com/feed/",
    ],
    "💻 IT NEWS": ["https://www.theregister.com/headlines.atom"],
    "🛠️ SYSADMIN": ["https://www.securityweek.com/feed/"],
}

FALLBACK_WORDS = [
    ("Patch", "a small update that fixes a bug or security hole.", "Install the patch today.", "correção / atualização"),
    ("Mitigation", "an action that reduces a risk but does not fully fix it.", "Apply the mitigation until the patch is out.", "mitigação"),
    ("Breach", "when attackers get into a system and steal data.", "The company confirmed a data breach.", "violação / vazamento"),
    ("Outage", "a time when a service stops working.", "The cloud outage lasted two hours.", "queda / interrupção"),
    ("Deprecated", "still works, but will be removed in the future.", "This API is deprecated, use the new one.", "obsoleto / descontinuado"),
    ("Rollback", "going back to the previous version after a problem.", "The update broke login, so we did a rollback.", "reversão"),
    ("Threat actor", "a person or group that carries out cyberattacks.", "The threat actor used phishing emails.", "agente de ameaça"),
]


def _fetch_headlines(url: str, limit: int = 4) -> list[tuple[str, str]]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 daily-cyber-news"})
    with urllib.request.urlopen(req, timeout=20) as r:
        root = ET.fromstring(r.read())
    items = []
    for item in root.iter():
        tag = item.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        title = link = ""
        for child in item:
            ctag = child.tag.split("}")[-1]
            if ctag == "title":
                title = (child.text or "").strip()
            elif ctag == "link":
                link = (child.text or child.get("href") or "").strip()
        if title:
            items.append((title, link))
        if len(items) >= limit:
            break
    return items


def build_fallback_digest(reason: str) -> str:
    lines = [
        f"Daily Cyber News - {TODAY}",
        "⚠️ The AI summary failed today, so here are the latest headlines without explanations.",
        f"(Reason: {reason[:300]})",
    ]
    for section, feeds in FALLBACK_FEEDS.items():
        headlines: list[tuple[str, str]] = []
        for feed in feeds:
            try:
                headlines += _fetch_headlines(feed)
            except Exception as e:
                log.error("RSS fetch failed: %s: %s", feed, e)
        lines.append("")
        lines.append(section)
        if not headlines:
            lines.append("No headlines available.")
        for title, link in headlines:
            lines.append(f"- {title}\n  {link}" if link else f"- {title}")
    word, meaning, example, pt = FALLBACK_WORDS[datetime.now(BRT).toordinal() % len(FALLBACK_WORDS)]
    lines += ["", "📚 WORD OF THE DAY", f"{word}: {meaning}", f'Example: "{example}"', f"In Portuguese: {pt}"]
    return "\n".join(lines)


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
    log.info("Sent %d message(s) to Telegram.", len(chunks))


def main() -> int:
    used_fallback = False
    try:
        digest = generate_digest()
    except Exception as e:  # noqa: BLE001
        log.error("AI summarization failed, using RSS fallback: %s", e)
        digest = build_fallback_digest(str(e))
        used_fallback = True
    out = Path("digests") / f"digest-{TODAY_ISO}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(digest + "\n", encoding="utf-8")
    log.info("Saved %s", out)
    try:
        send_telegram(digest)
    except Exception as e:  # noqa: BLE001
        log.error("Telegram delivery failed: %s", e)
        return 1
    if used_fallback:
        log.warning("Delivered fallback digest (AI summary unavailable).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
