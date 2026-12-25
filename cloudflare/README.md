# MEDDIS Cloudflare integration

This folder contains the Cloudflare Worker used by the Telegram Mini App and webhook bot.

## Architecture
- `../bot.py` and `../database.py` are the preserved legacy Python/aiogram implementation. They are not deleted or overwritten.
- `worker.js` is the Cloudflare runtime implementation served at `https://meddis-telegram.claudebote8.workers.dev`.
- The Worker uses the `meddis-db` D1 database through the `DB` binding. The Telegram bot webhook and Mini App API use the same tables, so appointments and services are shared.
- Telegram webhook endpoint: `/telegram`; Mini App: `/app`.
- Worker secrets: `BOT_TOKEN`, `ADMIN_ID`. Never commit secret values.

## Preserved bot workflows
The Worker webhook supports the legacy inline menu and flows for booking, services, own bookings/cancellation, admin menu, service activation, day-off calendar, working hours, visit completion/payment, statistics, gift certificates and one-time certificate redemption. The Mini App is available from the first button in the Telegram menu.

## Deployment
Deploy `worker.js` as a module Worker with:
- D1 binding `DB` -> `meddis-db`
- secret `BOT_TOKEN`
- secret `ADMIN_ID`
- Cron trigger `*/5 * * * *` for reminders

## Important
The Python source remains in the repository as the legacy implementation. Do not run its SQLite database as a second live booking database alongside D1: that would split records. The Cloudflare Worker is the live webhook runtime and D1 is the shared source of truth. Keep the Python implementation for reference/compatibility until a deliberate D1 adapter or migration is implemented.
