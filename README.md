## Telegram Parcel Tracking Bot

A simple Telegram bot that tracks parcels for multiple carriers and notifies you on updates. Supports Chronopost and BRT (best-effort HTML scraping), saves parcel history, and provides inline controls to check, edit, and delete tracked parcels.

### Features
- Add a parcel: choose carrier, provide tracking number, optional alias
- List all your parcels with latest status
- Check status on demand via inline button
- Edit alias/tracking number or delete parcels
- Periodic background polling with notifications
- SQLite storage with history of status events

### Setup
1. Create a Telegram bot and get the token from BotFather.
2. Copy `.env.example` to `.env` and set `TELEGRAM_BOT_TOKEN`.
3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Run the bot:

```bash
python main.py
```

Optionally set `POLL_INTERVAL_MINUTES` in `.env` (default 30).

### Notes on scraping
- The carriers' sites may change markup and block automated requests. The parsers are best-effort and may require adjustments for production use.
- If available, switch to official public APIs.

### Data model
- `users`: Telegram chat per user
- `parcels`: carrier, tracking number, alias, last status, ETA
- `parcel_events`: history of status updates

### Commands
- `/start` or `/list`: show parcels
- `/add`: add a new parcel

### Carriers
- Chronopost: `https://www.chronopost.fr/en/track-your-parcel`
- BRT: `https://www.mybrt.it/it/mybrt/my-parcels/incoming`
