# InvestIQ — Light Mode Default and Theme Persistence Report

**Date:** 2026-11-26  
**Application version:** 1.0.0  
**Scope:** Make Light Mode the only default and fallback, remove OS/browser theme influence, and guarantee that explicit Light/Dark choices persist across refresh, reopen, login/logout and navigation without changing financial data or Parts 1–9 behaviour.

---

## Final acceptance

**InvestIQ must always open in Light Mode when no saved preference exists. If the user explicitly selects Light Mode, it must remain Light Mode every time the application is reopened, regardless of the computer's Dark Mode setting.**

**Result: PASS.** Fresh starts, explicit Light selection, explicit Dark selection, OS Dark/Light emulation, browser close/reopen, logout/login, navigation and per-user database isolation were all verified in a real Chrome browser and against the live MySQL database.

---

## 1. Implemented

### Theme model

- `LIGHT` is the only default and the only fallback, both in the pre-React inline script and in React/local-storage/backend code.
- `SYSTEM` is no longer a selectable or stored theme. Legacy `SYSTEM` values are normalized to `LIGHT` on startup, in React state, in local storage and in backend read/write paths.
- There is no `matchMedia("prefers-color-scheme: dark")` lookup and no OS-driven theme selection anywhere in the application code. The dormant Vite asset's OS media query was also removed so no such rule remains in workspace assets.
- The inline startup script still exists, but only to apply a saved `DARK` choice before React mounts; it prevents a dark first paint without allowing the OS to choose a theme.
- Invalid, empty or corrupt stored values normalize to `LIGHT`.

### User interface

- Settings → Appearance now offers only **Light** and **Dark**. The previous **System Default** option was removed.
- Theme selection is applied immediately and saved automatically through the existing `savePreferences()` flow.
- Auth pages now follow the selected theme instead of always rendering dark.
- Dark-only glassmorphism auth form colours were scoped to `.auth-page`; application forms, modals, dropdowns and dialogs now follow the selected Light/Dark theme.
- Cards, tables, charts, forms, modals, dropdowns, confirmation dialogs, sidebars and navigation use themed variables in both modes.

### Storage and API

- Existing storage paths were retained: `investiq_theme`, `investiq_preferences` and `/api/settings/preferences`.
- The backend uses `THEMES = {"LIGHT", "DARK"}`, returns `LIGHT` when no row exists, rejects invalid themes with `Theme must be Light or Dark`, and maps legacy `SYSTEM` writes to `LIGHT`.
- Preferences remain scoped by `investor_id`; no duplicate theme system or new dependency was introduced.
- Logout/login restores the authenticated user's saved preference from the API; local optimistic updates roll back if a server save fails.

### Explicitly not changed

- No `.env` file was overwritten.
- No table was dropped, recreated or migrated for this change.
- No financial record, transaction, valuation, price-history, immutable-trigger or audit logic was modified.
- No SIP, AMFI NAV, multi-currency or simulated-price behaviour was changed.

---

## 2. Exact files changed

### Project files

| File | Change |
| --- | --- |
| `index.html` | Pre-React theme initialization uses `LIGHT` as fallback, normalizes legacy/invalid values, writes `investiq_theme`, and contains no OS theme lookup. |
| `src/context/AppContext.jsx` | Added single `normalizeTheme()` rule; default/fallback is `LIGHT`; legacy `SYSTEM` maps to `LIGHT`; React state, `data-theme`/`data-theme-choice`, local storage, server load, login restoration and save rollback all use the normalized value. |
| `src/pages/Settings.jsx` | Appearance selector now contains only Light and Dark; added the hint that Light is the default and device settings never choose the theme. |
| `src/index.css` | Added/restored themed rules for auth pages, modals, dropdowns, dialogs, tables and charts; scoped leaked dark auth form styles to `.auth-page`. |
| `src/assets/vite.svg` | Removed the dormant Vite asset's `prefers-color-scheme: dark` media query so no OS-theme rule remains anywhere in the workspace assets. |
| `backend/routes/settings_routes.py` | `THEMES` is now `LIGHT`/`DARK`; default preference is `LIGHT`; legacy `SYSTEM` is normalized to `LIGHT` on read/write; invalid theme error text updated. |
| `backend/test_settings.py` | Added Light-default, invalid-theme, legacy-`SYSTEM`, second-investor isolation and cleanup regression checks. |
| `docs/03_final_report.md` | Corrected stale “System Default” and “restored to System Default” statements. |
| `docs/04_light_theme_default_report.md` | New categorized report for this change. |

### Verification-only files outside the project workspace

These files were used to drive real Chrome and database checks; they are not application source files:

- `C:\Users\HP Laptop\AppData\Local\Temp\opencode\theme_matrix.mjs`
- `C:\Users\HP Laptop\AppData\Local\Temp\opencode\theme_isolation.mjs`
- `C:\Users\HP Laptop\AppData\Local\Temp\opencode\chart_probe.mjs`
- `C:\Users\HP Laptop\AppData\Local\Temp\opencode\integrity_check.py`

---

## 3. Tested

### Static and backend checks

- `python -m compileall -q backend` — **passed**.
- `python test_settings.py` — **52 passed, 0 failed**, including:
  - new investors without a preference receive `LIGHT`;
  - invalid theme `NEON` is rejected;
  - legacy `SYSTEM` is accepted only as `LIGHT`;
  - one investor saving `DARK` does not change another investor's `LIGHT`;
  - temporary investors and preference rows are cleaned up.
- Full backend suite in the final rerun: **423 checks, 0 failures** (`test_api.py` 71, `test_part1_otp.py` 33, `test_registration_email.py` 35, `test_part2_valuation.py` 65, `test_part3_features.py` 93, `test_safe_deletion.py` 74, `test_settings.py` 52). The new registration/SMTP suite does not change theme behaviour.
- `npm run lint` — **passed with warnings only** (existing React Fast Refresh, hooks and purity advisories; no errors).
- `npm run build` — **passed**. Only the non-blocking Vite chunk-size warning (~855 kB JS) remains.
- Backend health and preferences endpoint returned `theme: "LIGHT"` for the test investor when no preference row existed.

### Real browser verification

A real headless Chrome/158 CDP session against `http://localhost:5173/` completed **52/52 checks with 0 failures**, covering:

- Fresh app with OS Dark → Light Mode; fresh app with OS Light → Light Mode.
- No **System** option in Settings; light authentication card remains readable.
- Real form login; login preserves the Light default; API confirms `LIGHT` before any selection.
- Dark selection applies immediately, is saved to `/api/settings/preferences`, survives refresh, and is not overridden by OS Light while the app is open or after reload.
- Light selection similarly survives refresh, browser close/reopen, logout/login and OS Dark.
- All 14 pages render with the selected theme in both Light and Dark: Dashboard, Asset Catalogue, Buy/Sell, My Portfolio, Price History, Transactions, Mutual Funds, SIPs, Investment Goals, Dividends, Watchlist, Markets, Analytics and Settings.
- Tables, charts, forms, searchable dropdowns and confirmation dialogs follow the selected theme.
- Rendered Recharts pie surfaces were checked separately with an investor who has real holdings; both Dark and Light chart cards followed the active theme.
- No horizontal body overflow and no in-page console errors while navigating.
- Earlier responsive pass covered 1440×900, 768×1024 and 390×844 for all 14 pages.

### Browser-plus-database per-user isolation

A dedicated real-browser session completed **11/11 checks** with the OS emulated to Dark:

- Investor A started at Light with no local or server preference.
- Investor A selected Dark; raw DB row became `investor_id 7, theme DARK`.
- Investor B loaded with cleared local storage and received Light from the DB despite OS Dark.
- Investor B explicitly selected Light; raw DB row became `investor_id 8, theme LIGHT`.
- Investor A reload with cleared local storage restored Dark from the DB.
- Final raw DB rows before cleanup confirmed isolation: `investor_id 7 → DARK`, `investor_id 8 → LIGHT`.
- All browser-test preference rows were removed afterwards.

### Data integrity after testing

- Temporary preference, notification-preference and revocation rows were cleaned: all counts are `0`.
- The existing `backend/cleanup_test_rows.py` was used to remove the full backend suite's marked `TST*` test investors, stocks, portfolios, trades, holdings, prices, SIPs and audit rows; it restored all six triggers verbatim.
- All ten investors remain `ACTIVE`.
- Financial counts match the baseline exactly: `stock 16938`, `investor 10`, `transaction 17`, `holding 10`, `dividend 3`, `sip 0`, `investment_goal 1`, `manual_price_history 3`, `watchlist 5`.
- The original audit row remains intact: `deletion_id 16`, `transaction_id 12`, `investor_id 7`, `deleted_at 2026-11-26 16:46:14`.
- All six immutable triggers are present: `trg_manual_price_history_no_update`, `trg_manual_price_history_no_delete`, `trg_transaction_before_insert`, `trg_transaction_after_insert`, `trg_transaction_before_update`, `trg_transaction_before_delete`.

---

## 4. Remaining issues

**No functional issues remain for Light Mode defaulting or preference persistence.** The subsequent registration/SMTP/username/personalized-greeting work (documented in `docs/03_final_report.md`, §5) did not touch theme handling; the final full backend rerun was **423 checks, 0 failures**.

Non-blocking environment/deployment notes, unchanged by this work:

- `npm run lint` still reports pre-existing advisory warnings; there are no lint errors.
- `npm run build` still reports the pre-existing Vite chunk-size warning; the production build succeeds.
- SMTP credentials and a production-strength JWT `SECRET_KEY` still need to be configured by the deployer in the user-local `backend/.env`. No `.env` file was modified here.
- AMFI `NAVAll.txt` availability remains required for official mutual-fund reference NAVs; the app continues to avoid inventing NAVs when the source is unavailable.
