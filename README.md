# MBWW Watch Tracker — Phase 1

Automated watch availability + community intelligence tracker for [Microbrand Watch World](https://microbrandwatchworld.com).

Scrapes brand websites, monitors Reddit, computes proprietary scores, and emails subscribers — all running as an hourly Vercel Cron Job backed by Supabase PostgreSQL.

---

## Project structure

```
MBWW-Engine/
├── api/
│   └── cron/
│       └── scrape.py          Vercel cron endpoint (orchestrator)
├── db/
│   └── schema.sql             Full PostgreSQL schema (run once in Supabase)
├── scraper/
│   ├── db.py                  Connection pool (psycopg2)
│   ├── base_shopify.py        Shared Shopify scraper logic
│   ├── reddit_listener.py     PRAW Reddit mention poller
│   ├── scoring.py             Availability / Heat / Hype-Reality engine
│   ├── alerts.py              Alert trigger + Resend email sender
│   └── brands/
│       ├── traska.py          Traska (traskawatches.com)
│       └── farer.py           Farer (farer.co.uk)
├── .env.example               All required environment variables with descriptions
├── requirements.txt           Python dependencies
└── vercel.json                Cron schedule + function config
```

---

## Prerequisites

- Python 3.12+
- A Supabase project (PostgreSQL)
- A Vercel account
- A Resend account with `microbrandwatchworld.com` verified
- A Reddit "script" app at reddit.com/prefs/apps

---

## First-time setup

### 1. Clone and install dependencies

```bash
cd MBWW-Engine
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium      # only needed if Playwright fallback is used
```

### 2. Configure environment variables

```bash
cp .env.example .env
# Edit .env and fill in every value — see comments in the file
```

### 3. Apply the database schema

Open the Supabase SQL editor for your project and run the contents of `db/schema.sql`.
The file is idempotent (`IF NOT EXISTS`, `ON CONFLICT DO NOTHING`) — safe to re-run.

```
Supabase Dashboard → SQL Editor → New query → paste schema.sql → Run
```

### 4. Deploy to Vercel

```bash
npm i -g vercel          # if not already installed
vercel login
vercel --cwd .           # deploy from MBWW-Engine/ as the project root
```

Add every variable from `.env` to the Vercel project:

```
Vercel Dashboard → Project → Settings → Environment Variables
```

The cron job will start running automatically on the schedule defined in `vercel.json` (`0 * * * *` = every hour at minute 0).

### 5. Verify the first run

Trigger a manual run from the Vercel dashboard:

```
Vercel Dashboard → Project → Cron Jobs → scrape → Trigger
```

Or call the endpoint directly (replace with your Vercel deployment URL):

```bash
curl -H "Authorization: Bearer $CRON_SECRET" \
     https://<your-project>.vercel.app/api/cron/scrape
```

Expected response:

```json
{
  "ok": true,
  "total_elapsed_seconds": 12.4,
  "steps": {
    "scrape_traska": { "success": true, "watches_upserted": 24, ... },
    "scrape_farer":  { "success": true, "watches_upserted": 31, ... },
    "reddit":        { "success": true, "mentions_inserted": 7, ... },
    "scoring":       { "success": true, "watches_scored": 55, ... },
    "alerts":        { "success": true, "sent": 2, ... }
  }
}
```

---

## Adding a new brand

### Shopify brand (most common)

1. Create a new file `scraper/brands/<slug>.py`:

```python
import logging, os
from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

BRAND_CONFIG = BrandConfig(
    name="Brand Name",
    slug="brand-slug",
    website_url=os.getenv("BRANDNAME_URL", "https://brandwebsite.com"),
    currency=os.getenv("BRANDNAME_CURRENCY", "USD"),
    shopify=True,
)

def run() -> dict:
    return ShopifyScraper(BRAND_CONFIG).scrape()

if __name__ == "__main__":
    import json, logging as lg
    lg.basicConfig(level=lg.INFO)
    print(json.dumps(run(), indent=2))
```

2. Import and call it in `api/cron/scrape.py` alongside Traska and Farer:

```python
from scraper.brands.newbrand import run as run_newbrand
newbrand_result = _run_step("scrape:newbrand", run_newbrand)
```

3. Add the URL and currency env vars to `.env` and Vercel.

### Non-Shopify brand (Playwright)

Set `shopify=False` in `BrandConfig` and override `_fetch_all_products()` in a subclass of `ShopifyScraper`, or write a standalone scraper that returns the same `ParsedWatch` dataclass and calls `_upsert_watch()` directly.

---

## Scores reference

| Score | Range | Meaning |
|---|---|---|
| `availability_score` | 0.0 – 1.0 (or NULL) | 1.0 = in stock, 0.5 = low stock, 0.3 = pre-order, 0.2 = coming soon, 0.0 = sold out, NULL = unknown |
| `heat_score_7d` | 0 – ∞ | Weighted Reddit mention count over 7 days (positive=1, neutral=0.5, negative=0.2) |
| `heat_score_30d` | 0 – ∞ | Same, 30-day window |
| `hype_reality_index` | 0 – ∞ (or NULL) | Pre-release buzz ÷ sell-out speed. Higher = more hype delivered faster. NULL until sufficient data. |

---

## Alert types

| Type | Trigger |
|---|---|
| `restock` | Previous status = `sold_out`, current = `in_stock` |
| `low_stock` | Current = `low_stock`, previous ≠ `low_stock` |
| `new_release` | `watch.created_at` within last 2 hours |
| `limited` | New release + `is_limited = true` |
| `pre_order` | Previous ≠ `pre_order`, current = `pre_order` |
| `price_drop` | Latest price < subscriber's `price_ceiling` |
| `heat_spike` | `heat_score_7d` up >50% vs prior score row |
| `digest` | Weekly summary email (Monday 08:00 UTC by default) |

---

## Running individual steps locally

```bash
# Activate venv and load .env first
source .venv/bin/activate
export $(grep -v '^#' .env | xargs)

# Run each step independently
python -m scraper.brands.traska
python -m scraper.brands.farer
python -m scraper.reddit_listener
python -m scraper.scoring
python -m scraper.alerts
```

---

## Environment variables quick reference

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes | Supabase PostgreSQL connection string |
| `REDDIT_CLIENT_ID` | Yes | Reddit OAuth2 app client ID |
| `REDDIT_CLIENT_SECRET` | Yes | Reddit OAuth2 app client secret |
| `REDDIT_USERNAME` | Yes | Reddit account username |
| `REDDIT_PASSWORD` | Yes | Reddit account password |
| `RESEND_API_KEY` | Yes | Resend API key |
| `FROM_EMAIL` | Yes | Verified sender address |
| `CRON_SECRET` | Yes | Bearer token for cron endpoint security |
| `LOW_STOCK_THRESHOLD` | No | Units below which low_stock fires (default: 10) |
| `REDDIT_POLL_HOURS` | No | Look-back window in hours (default: 2) |
| `DIGEST_DAY_OF_WEEK` | No | 0=Mon … 6=Sun for weekly digest (default: 0) |
| `DIGEST_HOUR_UTC` | No | UTC hour for digest send (default: 8) |
| `SITE_BASE_URL` | No | Included in email footers |

Full descriptions are in `.env.example`.

---

## Deployment notes

- The Vercel deployment URL is private until a custom domain is explicitly connected.
- Never connect a custom domain without the operator's approval.
- The live Supabase project is `chuxccxvhwdfbjljdxcj.supabase.co` — schema changes must be reviewed before applying.
- Reddit usernames and deleted content are never stored — this is enforced in code, not just policy.
