# Finance-bot

A Telegram bot for logging shared household expenses into a Google Sheet.

## Features

- Per-user expense pages plus a global log in one spreadsheet, with RM→RUB totals via `GOOGLEFINANCE`
- Shared expenses: pick who paid and who it is for (equal shares), with an owner toggle to skip this when no guests are around
- Guest debts in RM and RUB in both directions, with settle-up, notifications, and `/cleanguest` to restart a guest page
- Undo for the last saved expense
- Monthly summary with a per-category breakdown
- English/Russian interface
- Invite-only registration: owners generate one-time QR invite links with `/invite`
- Failed writes are queued on disk and retried, so expenses are not lost on API hiccups

## Setup

1. Create a Google service account, share the spreadsheet with it, and provide its JSON key (file path via `GOOGLE_CREDENTIALS_FILE`, or content via `GOOGLE_CREDENTIALS_JSON`).
2. Set `BOT_TOKEN` (from @BotFather) and `OWNER_IDS` (comma-separated Telegram ids).
3. ```bash
   pip install -r requirements.txt
   python finance_bot_py.py
   ```

