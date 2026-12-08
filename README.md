# 🔐 Daily Cyber News

A daily digest of **cybersecurity, IT and sysadmin** news, delivered to **Telegram** every morning at ~6:00 (Brasília time).

- Written in **easy English** for non-native speakers
- Every **CVE**, software and acronym is **explained in simple words**
- Includes a **Word of the Day** with Portuguese translation
- Runs 100% on **GitHub Actions**, so no computer needs to be on

## How it works

```mermaid
flowchart LR
    A["GitHub Actions (cron 08:30 UTC)"] --> B["digest.py"]
    B --> C["Gemini API + Google Search"]
    C --> B
    B --> D["Telegram Bot"]
    B --> E["digests/ folder (history)"]
```

## Setup

1. **Telegram bot:** create it with [@BotFather](https://t.me/BotFather), then send `/start` to your bot.
2. **Gemini API key:** create one for free at <https://aistudio.google.com/apikey>.
3. **GitHub Secrets** (*Settings → Secrets and variables → Actions → New repository secret*):

   | Name | Value |
   |---|---|
   | `GEMINI_API_KEY` | your Gemini API key |
   | `TELEGRAM_BOT_TOKEN` | your bot token |
   | `TELEGRAM_CHAT_ID` | your chat id |

4. Optional **variables** (same page, *Variables* tab):
   - `GEMINI_MODEL`: primary model (default `gemini-3.5-flash-lite`)
   - `GEMINI_FALLBACK_MODEL`: model tried if the primary one is unavailable

   If the AI fails (after retries), the bot still sends the latest **RSS headlines** and a Word of the Day.
5. Test it: **Actions → Daily Cyber News → Run workflow**.

## Change the time

Edit the `cron` line in [`.github/workflows/daily.yml`](.github/workflows/daily.yml). Times are in **UTC** (Brasília = UTC−3).

> ⚠️ Never commit tokens or API keys. Use GitHub Secrets only.
