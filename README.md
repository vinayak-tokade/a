# SkillSwap — Peer Skill Exchange & Time-Credit Platform

**Tagline:** Teach • Earn • Learn  
**Student Name:** Vinayak Tokade  
**College Roll Number:** 2601040070

SkillSwap is a peer-to-peer skill exchange platform built with Python, Flask, SQLite, HTML5, CSS3, and vanilla JavaScript. Members trade 30- or 60-minute learning sessions using time-credits instead of money.

## Features

1. **Skill Marketplace (`/marketplace`)** — Search, category/level filters, sorting, mentor details, available slots, and booking restrictions.
2. **Credit Wallet (`/wallet`)** — Current balance, earned/spent/refunded totals, and transaction history.
3. **Session Booking (`POST /api/bookings`)** — Backend validation for credits, slot availability, past slots, active booking limits, overlapping sessions, and self-booking.
4. **My Sessions (`/sessions`)** — Booking status, cancellation/refund rules, and ratings for completed sessions.
5. **Mentor Desk (`/mentor`)** — Create offers, manage time slots, view bookings, and complete eligible sessions.

## Project structure

```text
skillswap/
├── api/index.py             # Vercel serverless entry point
├── app.py                   # Flask app factory, page routes and REST API
├── database.py              # SQLite schema, initialization and demo seed data
├── models.py                # Domain constants and errors
├── services/                # Booking, cancellation, marketplace, mentor, rating, wallet logic
├── templates/               # Jinja templates
├── static/                  # CSS, JavaScript and images
├── tests/                   # Pytest suite
├── vercel.json              # Vercel routing/build configuration
├── requirements.txt
└── .env.example
```

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env  # optional; edit the secret before using sessions locally
python app.py
```

Open `http://127.0.0.1:5050`. The database is created and seeded automatically at `instance/skillswap.db` on first run. To reset the demo data, stop the server and remove that database file.

## Run tests

```bash
pytest -v
```

## Deploy to GitHub

1. Create a new **private or public** GitHub repository.
2. Extract this project ZIP and open a terminal in the `skillswap` folder (the folder containing `app.py`).
3. Initialize and push the project:

```bash
git init
git add .
git commit -m "Prepare SkillSwap for deployment"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
git push -u origin main
```

Do not commit `.env`, database files, virtual environments, or secrets. The supplied `.gitignore` excludes them.

## Deploy to Vercel

This repository includes `vercel.json` and `api/index.py` for Vercel's Python runtime.

1. Sign in to Vercel and choose **Add New → Project**.
2. Import the GitHub repository containing the `skillswap` project files. Set the project root to the folder containing `vercel.json` and `app.py` if Vercel does not detect it automatically.
3. In **Project → Settings → Environment Variables**, add:
   - `SKILLSWAP_SECRET_KEY` — a long, unique random secret. Do not reuse the example value.
   - `SKILLSWAP_DB_PATH` — optional; leave unset to use `/tmp/skillswap.db` on Vercel.
4. Deploy. Subsequent pushes to the connected production branch will trigger deployments automatically.
5. Verify the deployment by opening `/api/health`, then test the homepage and the marketplace, wallet, sessions, and mentor pages.

### Important database limitation on Vercel

The included app currently uses SQLite. Vercel serverless functions do not provide a durable shared writable filesystem. The Vercel configuration therefore stores the SQLite file under `/tmp` so the demo can start, but **data may be reset between function instances/redeployments and concurrent instances may not share the same database**. Do not use this SQLite-on-`/tmp` setup for real users or important data. For a persistent production deployment, migrate the data layer to a managed PostgreSQL service (for example, Neon or Supabase) and configure its connection string as a Vercel environment variable before launch. Merely setting `SKILLSWAP_DB_PATH` to a normal Vercel project path does not make SQLite persistent.

## Alternative: Render with persistent SQLite

The `render.yaml` blueprint is retained for Render deployments. It provisions a persistent disk at `/var/data` and sets `SKILLSWAP_DB_PATH=/var/data/skillswap.db`. Persistent disks may require a paid Render instance. Deploy using Render's Blueprint flow if you want to keep SQLite without migrating the data layer.

## Demo walkthrough

1. **Landing page:** Explore the platform overview, demo member selector, and featured offers.
2. **Marketplace:** Search/filter offers and inspect available slots, own-offer restrictions, and fully booked states.
3. **Booking and wallet:** Book an available slot and verify the wallet ledger.
4. **Validation:** Check insufficient-credit, self-booking, overlap, and active-booking-limit validation.
5. **Sessions and mentor desk:** Cancel an eligible booking, switch to the relevant demo member, complete an eligible session, and submit a rating.

All seeded members and offers are fictional demo data.
