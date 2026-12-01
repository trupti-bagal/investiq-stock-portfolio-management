# InvestIQ – Stock Portfolio Management System

A beginner-friendly Indian investment tracker built with React + Vite, a Flask REST API and MySQL 8. It records **manual** trades, SIP instalments and dividends, keeps an auditable transaction history, and labels the source of every price or NAV. It does **not** place orders, move money or stream live market quotes.

## Architecture

| Layer | Technology | Default URL |
|---|---|---|
| Frontend | React + Vite | http://localhost:5173 |
| Backend | Flask REST API | http://localhost:5000 |
| Database | MySQL 8.x | `stock_portfolio_management` |

API base path: `http://localhost:5000/api`. Authentication uses bcrypt password hashes and JWT bearer tokens; all portfolio, transaction, dividend, goal, SIP and watchlist data is scoped to the logged-in investor. Customer registration works without email OTP; the separate administrator console is role-protected.

**Public deployment:** see `docs/05_deployment_guide.md` for production environment variables, migrations, CORS, HTTPS, DNS, Nginx/Gunicorn templates, admin recovery and exact publish steps. No credentials or private backups should be committed; `.gitignore` now excludes them.

## Prerequisites

- Node.js 18+ and npm
- Python 3.10+
- MySQL Server 8.x running locally

## Database setup

The database must already exist with the original schema. Create and verify a fresh backup before applying migrations:

```text
backups/backup_20261126_091418.sql   # --routines --triggers --single-transaction
```

Run the safe, ordered, idempotent upgrade (adds catalogue metadata, goals, SIPs, nullable prices, indexes, preferences, usernames, admin roles and the full-sale trigger fix; it never drops data tables):

```bash
cd backend
python migrate_all.py
python verify_deployment.py
```

Every migration keeps its own ledger in `schema_migration`, and the pre-fix trigger DDL is preserved in `schema_change_backup`. Take a backup first for production. Do not run the legacy `database/01_schema.sql` on an existing deployment.

Optional catalogue refresh scripts (they update/insert only and never overwrite existing prices):

```bash
cd backend
python import_nse_equity.py          # official NSE EQUITY_L.csv + index constituent CSVs
python import_amfi_mutual_funds.py   # official AMFI NAVAll.txt
python seed_indices.py               # reference-only index instruments (no invented levels)
```

Downloaded source files live in `backend/data_sources/`. The legacy `seed_instruments.py` / `seed_price_history.py` scripts create clearly labelled **simulated** sample data and are not needed for the real catalogue.

## Backend setup

```bash
cd backend
python -m venv venv
# Windows: venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env       # then edit MySQL credentials / JWT secret
python app.py                # dev only; FLASK_DEBUG defaults to false
```

For a public host use `backend/wsgi.py` with Gunicorn, `APP_ENV=production`, `FLASK_DEBUG=false` and a TLS reverse proxy; see the deployment guide. Create the initial admin once with `python setup_admin.py` after the migrations, then use `python recover_admin.py` for safe password recovery.

Health check: `GET http://localhost:5000/api/health` → `{"status":"ok"}`; it returns `503` when the database is unavailable.

## Frontend setup

```bash
npm install
npm run dev
```

Production build: copy the root `.env.example` to `.env`, set `VITE_API_URL`, then run `npm run build` (output in `dist/`). Vite embeds that value at build time; frontend env files must contain no secrets.

## What you can do

- **Asset Catalogue** – server-side paginated search, filter and sort across 16,000+ instruments; see sector/industry, exchange, instrument type, price source and last-updated time.
- **Buy / Sell** – record manual BUY/SELL trades with date, quantity and price; partial and full sells; average-cost accounting and realised P&L; overselling is rejected; reference-only instruments cannot be traded.
- **Portfolio** – holdings, current valuation, unrealised P&L, allocation charts and source labels; realised P&L and dividends are reported separately and never added to cost.
- **Mutual Funds & SIPs** – browse real AMFI NAVs, manage SIP plans, and record instalments manually as linked BUY transactions (units = amount ÷ NAV).
- **Goals** – create, update and delete savings goals with progress tracking.
- **Dividends** – create, edit, filter and delete dividend records with per-share and total amounts.
- **Watchlist** – track instruments with their recorded price source.
- **Markets & Analytics** – charts use only recorded price snapshots; when no snapshots exist, the chart stays empty instead of inventing a history.
- **Settings** – catalogue counts, source definitions and known limitations.
- **Manual price edit** – updates `stock.current_price`, sets `price_source='MANUAL'`, stamps `last_updated` and records a daily snapshot. Purchase price and average cost are never modified.

## Main API endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | Account and JWT |
| GET | `/api/stocks` | Paginated search with `search`, `category`, `exchange`, `sort`, `page`, `pageSize`, `isInvestable`; includes `total` and `facets` |
| POST | `/api/stocks/custom` | Add a user asset; de-duplicates symbol + exchange |
| PUT | `/api/prices` or `/api/stocks/<id>/price` | Confirm a manual price edit |
| GET | `/api/stocks/<id>/history` | Recorded price snapshots only |
| GET/POST | `/api/portfolios`, `/api/portfolios/<id>` | Portfolios and summary with separated metrics |
| GET | `/api/valuation/portfolio/<id>/history` | Recorded valuation history |
| GET/POST | `/api/transactions` | History with `type`, `search`, `dateFrom`, `dateTo`; validated BUY/SELL |
| GET/POST/PUT/DELETE | `/api/dividends`, `/api/goals`, `/api/sips` | Full CRUD with investor isolation |
| POST | `/api/sips/<id>/instalment` | Manual SIP instalment → linked BUY transaction |
| GET/POST/DELETE | `/api/watchlist` | Watchlist |
| GET | `/api/admin/stats`, `/api/admin/users` | Administrator-only statistics and customer management |

## Tests and cleanup

With the Flask server running:

```bash
cd backend
python test_api.py          # auth, catalogue, trades, P&L, CRUD, isolation
python test_admin_rbac.py   # paused OTP, role separation, admin APIs and live RBAC
python cleanup_test_rows.py # removes TST*/otptest* rows and restores all six triggers
python -m compileall -q backend
python verify_deployment.py # read-only post-migration integrity check
```

The tests create only clearly marked `TST*` rows. Always run the cleanup script afterwards.

## Data sources and limitations

| Source | What is real | Coverage |
|---|---|---|
| AMFI `NAVAll.txt` | Scheme code, AMC, category, plan/option, NAV and NAV date | 14,244 schemes in the catalogue; 14,239 with a valid NAV at import |
| NSE `EQUITY_L.csv` + index constituent CSVs | Symbol, company name, industry, listing | 2,644 NSE listings; 504 rows with official industry data |
| Existing seeded data | 74 legacy sample prices, labelled `SIMULATED` | Sample only, **not** live prices |
| Manually added assets | Only prices you enter and confirm | Labelled `MANUAL` |

- **No live prices.** There is no licensed real-time market data feed.
- **BSE bulk coverage is limited** to existing/manually added instruments: the official bulk BSE scrip file returned HTML/403 from this environment.
- **ETF and index-fund bulk coverage is limited**: no verified official bulk feed was reachable. Existing records are preserved; add missing instruments manually with a verified price.
- **Indices and forex are reference-only** and cannot be traded in this tracker.
- **No payments or bank/broker integration.** SIP instalments and dividends are manual records.
- Unpriced instruments use `current_price = NULL`, `price_source = 'UNAVAILABLE'`; valuation temporarily falls back to average cost and is clearly flagged.

Passwords are hashed with bcrypt, JWT is used for authentication, and `.env`, private backups and bytecode are ignored before Git is initialized. Keep production secrets in the hosting platform's secret store, never in frontend code or source control.

