# 02 — System Design

## Architecture

```text
Browser (React + Vite)
        │  HTTPS/JSON + JWT bearer token
        ▼
Flask REST API  (backend/app.py + backend/routes/*.py)
        │  mysql-connector queries
        ▼
MySQL 8  stock_portfolio_management
        │  tables + views + stored procedures + triggers
```

The frontend never writes directly to the database. All state is loaded through the API by `src/context/AppContext.jsx` and `src/context/AuthContext.jsx`.

## Database model

Core tables: `investor`, `portfolio`, `company`, `stock`, `holding`, `transaction`, `dividend`, `watchlist`, `stock_price_history`, `schema_migration`, `schema_change_backup`.

Upgrade tables: `investment_goal` (goal targets/progress) and `sip` (SIP plans). `transaction.sip_id` links a manual instalment to its plan; the index `idx_transaction_sip` supports lookups.

Important constraints and objects:

- `chk_holding_quantity` and `chk_holding_average_buy_price` prevent invalid holdings.
- `trg_transaction_before_insert` / `before_update` reject trades dated before the latest recorded trade.
- `trg_transaction_after_insert` updates holdings on BUY, reduces them on SELL and deletes a holding only when the full quantity is sold. Its pre-fix DDL is stored in `schema_change_backup`.
- `trg_transaction_before_delete` protects holdings from inconsistent deletions.
- Views: `v_holding_valuation`, `v_portfolio_summary`, `v_investor_portfolio_summary`, `v_dividend_income_by_portfolio`, `v_realized_pnl_by_portfolio`, `v_current_holding_price_history`.
- Stored procedures: `sp_buy_transaction`, `sp_sell_transaction`, `sp_record_transaction`, `sp_get_portfolio_summary`.
- Migration ledger: `phase_16_upgrade_v1`, `phase_16_full_sell_fix_v1`.

All schema changes are incremental and guarded by existence checks; see `backend/migrate.py`.

## Module descriptions

### Dashboard
| Item | Details |
|---|---|
| Input | Holdings, summary, goals, SIPs, dividends and recorded snapshots from the API |
| Processing | Remaining cost basis, unrealised P&L, separate realised P&L and dividend totals |
| Output | Summary cards, recorded valuation chart, allocation chart |
| Components | `Dashboard.jsx` |

### Asset Catalogue
| Item | Details |
|---|---|
| Input | Paginated `/api/stocks` results with search/category/exchange/sort |
| Processing | Server-side filtering, faceted counts, source labels, manual price edit |
| Output | Instrument table with symbol, name, sector/AMC, exchange, price/NAV and source |
| Components | `Stocks.jsx`, `Markets.jsx` |

### Buy / Sell
| Item | Details |
|---|---|
| Input | Instrument, quantity, price per unit, date; confirmation step |
| Processing | Backend validates positive values, trade date order, tradable flag and available quantity; triggers update holdings and realised P&L |
| Output | Holding and transaction updates; no negative holdings |
| Components | `BuySell.jsx`, `Transactions.jsx` |

### Portfolio
| Item | Details |
|---|---|
| Input | Holdings from `/api/portfolios/<id>`, catalogue details from `/api/stocks/<id>` |
| Processing | Quantity × average cost; quantity × labelled current price; unavailable prices fall back to cost and are flagged |
| Output | Holdings table, allocation and sector charts, separated P&L metrics |
| Components | `Portfolio.jsx` |

### Analytics
| Item | Details |
|---|---|
| Input | `/api/portfolios/<id>/history` and SELL transaction P&L |
| Processing | Period change from actual snapshots; monthly realised P&L aggregation |
| Output | Valuation area chart and realised-P&L bar chart; empty states instead of invented data |
| Components | `Analytics.jsx` |

### Watchlist
| Item | Details |
|---|---|
| Input | Investor-scoped `/api/watchlist` rows |
| Processing | Join to catalogue for the recorded price and source |
| Output | Tracked instruments with source labels |
| Components | `Watchlist.jsx` |

### Mutual Funds & SIPs
| Item | Details |
|---|---|
| Input | AMFI NAV catalogue, SIP plan fields, manually entered instalment amount/NAV/date |
| Processing | instalment units = amount ÷ NAV; a BUY transaction is recorded with `sip_id`; totals come from linked transactions, not elapsed months |
| Output | SIP list with status, units and invested amount; instalment history |
| Components | `MutualFunds.jsx` |

### Dividends
| Item | Details |
|---|---|
| Input | Portfolio, stock, dividend per share, eligible shares, payment date |
| Processing | amount = per-share × shares; CRUD constrained by investor ownership |
| Output | Dividend table, filters and running income total |
| Components | `Dividends.jsx` |

### Investment Goals
| Item | Details |
|---|---|
| Input | Goal name, target and current amount, target date, status |
| Processing | progress = current ÷ target × 100 |
| Output | Goal cards with progress bars |
| Components | `Goals.jsx` |

## Data flow (manual BUY)

```text
User confirms BUY in BuySell.jsx
        │
        ▼
POST /api/transactions  {portfolio_id, stock_id, BUY, quantity, price, date}
        │  validate ownership, tradable flag, positive values, date order
        ▼
INSERT INTO transaction
        │  trg_transaction_after_insert
        ▼
INSERT/UPDATE holding (quantity and weighted average cost)
        │
        ▼
Frontend reloads holdings + transactions and renders updated portfolio
```

A SELL follows the same path but checks available quantity first, records realised P&L using average cost, and removes the holding when the full quantity is sold.

## Non-functional requirements

| Requirement | How achieved |
|---|---|
| Performance | Server-side pagination (24 rows default), indexed search columns, cached catalogue subset in context |
| Usability | Confirmation steps, source labels, honest empty states, beginner-friendly help text |
| Responsiveness | CSS grid/flex breakpoints at 900px and 760px |
| Reliability | MySQL transactions/constraints, DB-backed state, idempotent migrations, pre-change backup |
| Security | bcrypt hashes, JWT auth, investor-scoped queries, validation on all writes, no committed secrets |
| Maintainability | Blueprint-based Flask routes, React context providers, labelled migration ledger |
| Data honesty | `NULL`/`UNAVAILABLE` instead of invented prices; `SIMULATED` for legacy samples; `AMFI` for real NAVs |

## UI principles

1. Green for gains and red for losses, with text labels so colour is not the only signal.
2. Card-based summaries and clear page titles/subtitles.
3. Persistent sidebar grouped into Main Menu, Investments and Tools.
4. Tables for detailed records and server-side pagination for large catalogues.
5. Charts only from recorded snapshots; empty states explain what to record next.
