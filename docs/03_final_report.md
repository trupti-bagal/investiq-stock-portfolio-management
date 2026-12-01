# InvestIQ — Final Verification Report

**Final verification date:** 2026-11-27; latest incremental verification 2026-11-28  
**Application version:** 1.0.0  
**Scope:** In-place redesign and completion of Parts 5–9 while preserving Parts 1–4, existing user data, and financial-calculation rules. Later rounds added readable stock/mutual-fund catalogues, explicit SIP timelines, official AMFI historical NAV lookup, paused email OTP verification, an isolated role-based administrator console, historical out-of-order trade recording, customer-only password recovery (sections 8–9), and the in-place simplified automatic SIP workflow (section 10).

---

## 1. Implemented

### Preserved from the existing application
- JWT login/registration flow and all OTP routes (OTP verification is currently paused by configuration), investor-scoped portfolios, holdings, transactions, manual prices, valuation history, watchlist, mutual funds, SIP tracking, goals and dividends.
- Official AMFI `NAVAll.txt` reference data for mutual funds; no simulated or invented NAVs.
- Manual price model for equities and mutual funds; missing prices continue to produce `null`/“Not Updated” rather than fabricated values.
- Stored-procedure-authoritative trades. `transaction.total_amount` remains generated and is not inserted directly.
- Audited soft deletion of transactions and all six immutable database safeguards.
- Custom asset ownership rules and the official catalogue.
- Existing financial records and audit rows. No table was dropped and no investor record was deleted.

### Settings (all eight sections)
- **Profile:** name, username, phone and risk profile editing; email is intentionally read-only with an explanation; verification status (from either API spelling) and member-since information.
- **Appearance:** Light and Dark only, plus compact tables, higher contrast and reduce-motion preferences. Light is the default and fallback; the operating system never selects the theme. The saved choice is applied before React mounts and persists in both local storage and the database across refreshes and logins.
- **Security:** strong password validation, password change, current-device sign-out, all-device sign-out, account-security information, explicit “2FA not enabled” and SMTP status text.
- **Notifications:** five in-app confirmation categories with an explicit warning that no email, SMS or push delivery is performed.
- **Portfolio preferences:** INR-only display, four date formats, searchable default-portfolio selector, and explanatory text for unsupported currency conversion.
- **Data management:** authenticated CSV exports for transactions, holdings, dividends, SIP plans and SIP instalment history, scoped to the signed-in investor.
- **Account management:** account status, active portfolio, session controls, and a typed `DELETE` confirmation for deactivation with a data-retention preview. Deactivation retains financial and audit history.
- **About:** InvestIQ name, version 1.0.0, purpose, technology stack, official NAV source, catalogue counts, and “Benchmark rankings: Not available”.

### Global UI/UX
- Consistent fintech theme, spacing, typography, navigation, tables, forms, modals and sidebars across desktop, tablet and mobile layouts.
- Responsive layouts verified at 1440 px, 768 px and 390 px. Wide tables use explicit horizontal scroll wrappers instead of overflowing the page.
- Searchable dropdowns, useful empty states, confirmation dialogs, inline validation messages, loading states, error boundaries, toast accessibility and a favicon/title update.
- Fixed a real Analytics blank-screen bug caused by calling `toFixed()` on a `null` valuation.
- Fixed Markets Retry no-op, Settings catalogue error reporting, nested `.main-area`, un-debounced transaction search, native dialogs in Dividends/Goals/MutualFunds, and light-theme sidebar contrast.

### Database and API safeguards
- Verified backup created before schema changes: `backups\backup_uiux_pre_20261126_170246.sql` (6,421,475 bytes). A second 0-byte file, `backups\backup_uiux_part5_pre_20261126_172953.sql`, was not relied upon.
- Additive migration `settings_preferences_v1`: nullable investor columns plus `investor_preference`, `investor_notification_preference` and `auth_token_revocation`; no existing financial rows changed.
- Parameterized queries, investor-scoped exports, account-status checks, JWT `jti` revocation and indexes on revocation fields.
- New settings and export blueprints registered in `backend/app.py`.

### Catalogue, SIP timeline and NAV additions (2026-11-27)
- Stock catalogue rows now lead with the readable company/scheme name and show the symbol as secondary text. Sector aliases are normalized for display and filtering, while genuine NSE/BSE duplicate listings remain separate rows.
- Mutual-fund catalogue rows show each distinct AMFI code, plan and option separately, with real fund-house names, category/plan/option/NAV-status filters, alphabetical sorting and live search. `Kotak Mahindra Mutual Fund` displays and filters as `Kotak Mutual Fund` without altering stored data.
- In the 2026-11-27 round, SIP plans generated a month-by-month timeline from the chosen start month. Elapsed months defaulted to `UNPAID`, future months to `PENDING`, and only an explicit confirmation created a real BUY transaction. `SKIPPED` was an explicit state; corrections retained the original transaction and added an audited reversing SELL plus replacement BUY. The current state model is in section 10.
- Official AMFI NAV is preferred for past months. Lookup uses scheme/plan/option matching and rejects ambiguous matches. In that 2026-11-27 round, missing NAV was surfaced as an explicit unavailable response; no today’s NAV or invented value was substituted. That beginner-facing manual-entry path was replaced by the simplified automatic workflow in section 10, where unavailable NAV stays `PENDING` and is retried server-side.
- The additive migration created only `sip_instalment_state`, `nav_lookup_cache` and `nav_update_status`. No financial table was dropped or recreated.
- The 2026-11-28 work improved this existing SIP feature in place; no duplicate SIP feature was created. See section 10 for the current workflow and final counts.
- Fixed `dateFormat` in the settings response and a `navDate` reference error in the payment-confirmation modal found during real browser testing.

### OTP pause and administrator console (2026-11-27)
- `EMAIL_VERIFICATION_REQUIRED=false` is the new default. Registration creates a verified customer account and returns a usable JWT immediately; no SMTP, Resend or DNS service is contacted or configured. `/api/auth/verify-otp` and `/api/auth/resend-otp` remain registered and return an explicit `410` “not required” response while paused. OTP suites force verification mode on and restore the setting afterwards.
- Additive migration `admin_role_v1` added `investor.role VARCHAR(20) NOT NULL DEFAULT 'INVESTOR'` plus `idx_investor_role`. There is no second user table. Registration ignores any submitted `role`, so customers cannot self-assign administrator access.
- JWTs now carry `role`; `auth_required` loads the live database role on every request, and `admin_required` rejects non-admins with `403`. A stale admin token loses access immediately after demotion or deactivation.
- `backend/setup_admin.py` creates the single initial administrator from `ADMIN_EMAIL`/`ADMIN_PASSWORD` or a hidden `getpass` prompt. The password is bcrypt-hashed, never printed, never sent to the frontend, and the script refuses to create a second administrator.
- New `/api/admin/stats`, `/api/admin/users`, `/api/admin/users/<id>` and `/api/admin/users/<id>/status` endpoints are guarded by `auth_required` + `admin_required`. Responses exclude password, OTP and token-version fields. Statistics and user lists count customers only and are derived from live `investor`, `portfolio`, `holding`, `transaction`, `sip` and catalogue records.
- User management supports pagination, search by name/username/email, status filtering, registration date, last login, activity counts, deactivation and reactivation. Deactivation revokes existing sessions and retains all financial and audit history.
- New hash-routed UI: `AdminLogin`, `AdminShell` sidebar, `AdminDashboard` and `AdminUsers`. The dashboard has DB-derived stat cards, a six-month registration chart, account-status breakdown and recent registrations; the customer login page links to the separate admin sign-in. Existing customer pages and navigation are unchanged.

---

## 2. Tested

### Automated backend and static checks
- Backend suites passed in the 2026-11-27 rerun: `test_api.py` (71), `test_part1_otp.py` (33), `test_registration_email.py` (35), `test_part2_valuation.py` (65), `test_part3_features.py` (93), `test_safe_deletion.py` (74), `test_settings.py` (52), `test_catalogue_sip_features.py` (21 assertions), and `test_admin_rbac.py` (37) — **481 checks, 0 failures**. The newer 2026-11-28 final rerun is recorded in section 10.
- `python -m compileall -q backend` — passed.
- `npm run test:greeting` — `greeting: 7 assertions passed`.
- `npm run build` — passed. Only the non-blocking Vite chunk-size warning remains (`891.65 kB` JS, `239.67 kB` gzip).
- `npm run lint` — completed with warnings only; no errors. Warnings are React Fast Refresh/style and `set-state-in-effect`/hooks advisories, not functional failures.
- Backend health (2026-11-27): `http://127.0.0.1:5000/api/health` returned `{"status":"ok"}`.

### Real browser verification
- In-app Chromium: every page opened and verified — Dashboard, Asset Catalogue, Buy/Sell, My Portfolio, Price History, Transactions, Mutual Funds, SIPs, Dividends, Goals, Watchlist, Markets, Analytics and Settings. No console errors.
- Headless Chrome via CDP at **1440×900**, **768×1024** and **390×844**: all 14 pages rendered with no console errors, no uncaught exceptions, no horizontal body overflow and no visible error boundaries. Table wrappers scroll internally where expected.
- Theme verification: Light and Dark were applied to cards, tables, forms, modals, dropdowns, dialogs and navigation, persisted after reload, browser close/reopen and logout/login, and never followed the OS theme. A genuine light-theme sidebar/logout-button contrast issue and a dark-only auth form style leak into application modals were found and fixed.
- Settings flows: profile validation and save, weak-password rejection, notification toggles, appearance toggles, date-format save/restore, searchable default-portfolio selection, four CSV downloads, account-deletion preview, wrong-password rejection, logout confirmation dialogs and sidebar logout.
- Exports: all four CSVs downloaded with correct headers; empty records for the test investor confirmed investor scoping.
- Empty states, missing-price messaging, and previously reported wording were preserved:
  - “Update your asset prices to calculate your current portfolio valuation.”
  - “Your watchlist is empty. Add stocks or mutual funds you want to track.”

### Final-round browser checks (2026-11-27)
- Dashboard showed `Good morning, Test User!` at 23.2 px with the exact subtitle `Here's your portfolio at a glance.`; no console errors.
- Asset Catalogue search for `Tata Steel` showed `Tata Steel Limited` as the primary name (15.2 px, weight 700) and `TATASTEEL` as secondary text (12.16 px, weight 500). The earlier inverted hierarchy was found and corrected in `src/index.css`.
- Mutual Funds showed 57 fund-house choices and 951 Kotak schemes when searching `Kotak`, with distinct AMFI codes and separate plans/options. Markets showed fund-house groups such as `Aditya Birla Sun Life Mutual Fund · 425 schemes` and `Axis Mutual Fund · 399 schemes`; `document.documentElement.scrollWidth` matched `clientWidth` at the available 1000 px viewport.
- A temporary SIP starting `2026-09` generated `September`, `October` and `November 2026` rows, all `UNPAID`. The timeline displayed paid/unpaid/skipped totals and the last official NAV update. Opening **Confirm** initially exposed a real `navDate is not defined` runtime error; it was fixed, the page was reloaded, and the modal then opened cleanly with no console errors.
- Clicking **Look up official NAV for September 2026** filled `₹13.7981` with NAV date `2026-09-01`, source `AMFI`, and message `Official AMFI NAV published for this date. NAV date: 2026-09-01.` The **Mark as Paid** button was deliberately not clicked, so no transaction or holding was created.
- The unavailable path was checked through the 2026-11-27 API: `GET /api/sips/77/nav?date=2000-01-01` returned `422`, `nav: null`, `manualEntryRequired: true`, and `No matching scheme NAV was published by AMFI for this date`. No value was invented. In the simplified 2026-11-28 workflow, confirmation no longer asks the beginner for manual NAV; it returns `202` with `pendingNav: true` and leaves the month `PENDING` (section 10).
- The earlier 1440 px, 768 px and 390 px layout checks remain applicable because the final changes were typography, a settings key and a modal variable fix; no responsive layout structure was altered. No console errors remained after the final reload.

### Admin/OTP browser verification (2026-11-27)
- `#/admin/login` rendered the dedicated administrator form with no customer navigation. A temporary backend-created admin signed in successfully and the shell redirected to `#/admin` with no console errors.
- The dashboard showed live values: `Total Registered Users 10`, `Active Users 10`, `Transactions 17`, `Stock Holdings 10`, `Mutual Fund Investments 0`, `SIPs 0`, `New Users This Month 7`; the six-month chart, status bar and recent-registration table all rendered from `/api/admin/stats`.
- User Management listed 10 customers, searched `trupti` down to one account, opened details with registration date/last login/activity counts, and displayed no password, OTP or token fields. The admin account was not listed as a customer.
- After admin sign-out, unauthenticated `GET /api/admin/stats` returned `401`; a direct anonymous visit to `#/admin/users` returned the Admin Login screen.
- A new customer registered through the normal form with OTP paused and landed directly on the customer dashboard with a token; no verification-code screen appeared. That token received `403` from `/api/admin/stats`, and `#/admin` showed the restricted-area page.
- Existing customer `test3@example.com` / `password123` still signed in. Dashboard, Asset Catalogue, Mutual Funds, SIPs and Transactions opened without error boundaries; a reload left no console errors.
- Temporary browser admin/customer rows were removed; the single configured administrator and all 10 original customers remain.

### Data integrity after all tests
- All six triggers are present:
  - `trg_manual_price_history_no_update`
  - `trg_manual_price_history_no_delete`
  - `trg_transaction_before_insert`
  - `trg_transaction_after_insert`
  - `trg_transaction_before_update`
  - `trg_transaction_before_delete`
- Financial counts at that 2026-11-27 point matched the pre-migration baseline: `stock 16938`, `investor 11` (10 customers + 1 administrator), `transaction 17`, `holding 10`, `dividend 3`, `sip 0`, `investment_goal 1`, `manual_price_history 3`, `watchlist 5`.
- The temporary browser-verification SIP, its instalment state, and all test-generated `nav_lookup_cache` / `nav_update_status` rows were removed; at that point those three tables were empty and the SIP page showed `My SIPs (0)` and `No SIPs yet.`. Section 10 records the later preserved SIP.
- The original deletion audit row remains: `deletion_id 16`, `transaction_id 12`, `investor_id 7`. No test audit rows remain.
- All ten customers and the one administrator remain `ACTIVE`; no `deleted_at` values were set by testing. Preferences, notification preferences and token revocations are all `0`. `stock.current_price` is still null for all rows; AMFI reference NAVs never overwrite it.
- Temporary test rows and browser-test preference/revocation rows were cleaned. Registration/browser-test accounts, including the throwaway browser admin, were removed after verification. The original deletion audit row `deletion_id 16` and the earlier historical audit rows remain unchanged. Test account `test3@example.com` remains usable with its original password; its dashboard greeting used the saved profile name (`Good morning, Test User!` in the final check).

---

## 3. Require configuration

- **Email verification / SMTP:** `EMAIL_VERIFICATION_REQUIRED=false` by default, so registration creates a verified account immediately and never contacts an email provider. To restore 6-digit OTP verification, set `EMAIL_VERIFICATION_REQUIRED=true` and configure `SMTP_HOST`, `SMTP_PORT`, `SENDER_EMAIL`, and, when the provider authenticates, `SMTP_USERNAME` / `SMTP_PASSWORD` in the user-local `backend/.env`; keep `SMTP_USE_TLS=true` for normal providers (port 465 uses implicit SSL). With verification enabled but SMTP unconfigured, register/resend returns an explicit configuration error instead of claiming delivery. `backend/.env.example` documents these variables with placeholders only. Verification used a throwaway local SMTP capture process with environment variables set only in that process; real inbox delivery requires the deployer’s credentials.
- **Initial administrator:** run `python migrate_admin_role.py`, then `python setup_admin.py` with `ADMIN_EMAIL` / `ADMIN_PASSWORD` in `backend/.env` or with a hidden interactive prompt. The password is bcrypt-hashed, no frontend code contains it, and a second administrator cannot be created while one exists. Keep `backend/.env` private and change the administrator password with a dedicated secure process when handing over the deployment.
- **JWT signing secret:** a strong production `SECRET_KEY` of at least 32 bytes should be configured in `backend/.env`. PyJWT emitted an `InsecureKeyLengthWarning` for the current 20-byte development key; authentication still worked during verification.
- **AMFI reference data:** latest reference NAVs use `https://www.amfiindia.com/spages/NAVAll.txt`. Historical SIP lookup uses AMFI’s dated endpoints (`all_for_date`, scheme list and `historical_period`), with the bulk download URL as a documented alternative. The historical payload contains scheme/plan/option but no AMFI code, so matching is deliberately strict and ambiguous matches are rejected. If AMFI cannot be reached or has no NAV for the requested date, confirmation returns `202` with `pendingNav: true`, leaves the month `PENDING`, stores no units and creates no BUY; `RETRY_NAV` retries the official historical lookup. No today’s NAV, purchase price, manual asset price or invented value is used as a past month’s NAV. Reference NAVs never overwrite `stock.current_price`.
- **Simplified SIP NAV lookup settings:** private `backend/.env` supports `AMFI_HISTORY_URL` (dated official NAV API, default `https://www.amfiindia.com/api/nav-history`), `AMFI_REQUEST_TIMEOUT_SECONDS=20` and `AMFI_MAX_LOOKBACK_DAYS=10`. The lookback covers weekends, holidays and month boundaries by using the last actually published NAV. These are documented in `backend/.env.example` and read by `backend/config.py`; keep the official HTTPS endpoint unless a deployer supplies an approved mirror.
- **Deployment hardening:** HTTPS, secure cookie/token handling, production CORS origins and server-side rate limiting should be configured for a public deployment. These are environment/deployment settings, not missing application screens.
- **Production logging/monitoring:** error logs, backup scheduling and alerting should be configured by the deployer. The manual pre-change backup in this workspace is not a scheduled backup system.

---

## 4. Not implemented

- Push notifications, SMS notifications and notification emails. The Notifications page only controls in-app confirmation messages.
- Login two-factor authentication. The UI states “Not enabled”; no authenticator or SMS 2FA flow exists.
- Multi-currency conversion. INR is the only supported display currency; no unverified FX conversion is performed.
- Benchmark or mutual-fund ranking comparisons. The app reports “Not available” rather than presenting unauthoritative ranks.
- Bank mandates, auto-debit, payment collection or brokerage order placement. SIP plans and monthly instalment rows are local records with automatic scheduling/generation; no real payment or brokerage order is placed. See section 10 for the simplified automatic SIP workflow.
- Automatic equity price feeds. Prices remain manually recorded and per-investor.
- Hard deletion of financial history. Account deactivation disables sign-in and retains transactions, holdings, prices and audit records.
- Self-service account reactivation after deactivation. An administrator can reactivate from **User Management**; customers cannot restore their own accounts.
- Real-time streaming market data, advanced charting packages, or external portfolio benchmarking.
- Automated production backup scheduling and monitoring/alerting (see *Require configuration*).

---

## 5. Registration, SMTP verification, username and personalized greeting

### Root cause

- `backend/.env` contained no `SMTP_*` variables, so `smtp_configured()` was false and registration stopped with an honest `503` before creating an account or sending anything. The app never pretended an email had been delivered.
- The runtime `investor` table had no `username` column, so a username could not be stored with the profile. No verification bypass, mock delivery or hardcoded greeting was introduced to work around either problem.

### Implemented

- Create Account now requires **Full Name** (2–120 characters), **Username** (3–30 characters; letters, digits, `_`, `.`, `-`), **Email Address**, **Password** and **Confirm Password**, plus Risk Profile. Client and server validate every field; duplicate email and duplicate username return separate, clear errors. Existing API callers must now send `confirmPassword` too.
- `backend/migrate_registration.py` added a nullable unique `investor.username`, safely backfilled all 10 existing accounts with unique slugs, and recorded ledger `registration_username_backfill_v1`. No table was dropped or recreated.
- SMTP sends a real 6-digit code. The OTP is bcrypt-hashed at rest and is never returned, logged, stored in plaintext or exposed by an API. Verify, resend, 60-second resend cooldown, 5-minute expiry, invalid-code attempt lockout and account activation only after successful verification are preserved. Delivery failure rolls back account creation; resend failure leaves the previous OTP and cooldown unchanged.
- `backend/email_service.py` now reports the exact missing configuration variables and gives a truthful delivery error. `backend/config.py` adds `SMTP_USE_TLS`; `backend/.env.example` documents `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SENDER_EMAIL` and `SMTP_USE_TLS`. `.env` was not modified.
- Login and `/api/auth/me` return both `name` and `username`. Settings displays/edits the username and accepts verified status from either `emailVerified` or `email_verified`. Dashboard uses `greetingForUser(user)` from `src/utils/greeting.js`, preferring the saved full name, then username, then `investor`, with a time-aware prefix.

### Exact files changed

| File | Change |
| --- | --- |
| `backend/routes/auth_routes.py` | Username validation/storage, duplicate email/username checks, `confirmPassword` requirement, username in login/me, safe username profile update, `retryAfter` in register response and activation-after-verification. |
| `backend/email_service.py` | Actionable missing-configuration error and honest delivery-failure error; no credentials or OTP values exposed. |
| `backend/config.py` | Added `SMTP_USE_TLS` while retaining existing SMTP/OTP settings. |
| `backend/.env.example` | Documented the required SMTP variables without secrets. |
| `backend/migrate_registration.py` | Idempotent nullable unique `username` migration, safe backfill and ledger entry. |
| `backend/test_registration_email.py` | New real-local-SMTP end-to-end suite: delivery, OTP lifecycle, validation, duplicates, profile/greeting data and no plaintext OTP. |
| `src/pages/Auth.jsx` | Five-field registration form, client validation, delivery-success notice, expiry-aware OTP copy and resend/cooldown messaging. |
| `src/pages/Settings.jsx` | Username display/edit and verified-status fallback. |
| `src/pages/Dashboard.jsx` | Uses the shared personalized greeting helper. |
| `src/utils/greeting.js` | New shared time-aware greeting helper. |
| `src/context/AuthContext.jsx` | Carries `name`/`username` from login and `/auth/me`. |
| `src/index.css` | Auth success banner styling and light-theme override. |

### Tested

- `backend/test_registration_email.py` ran a real local SMTP capture server, captured a real delivered message and extracted the OTP only inside the test: **35 passed, 0 failed**.
- Registration-era full backend rerun: **423 checks, 0 failures** (`test_registration_email.py` 35, `test_part1_otp.py` 33, `test_part3_features.py` 93, `test_api.py` 71, `test_settings.py` 52, `test_part2_valuation.py` 65, `test_safe_deletion.py` 74). The final catalogue/SIP rerun added 21 more checks; see section 2 and section 6.
- `python -m compileall -q backend` passed. `npm run lint` completed with warnings only and `npm run build` passed after the frontend edits.
- Real in-app Chrome: all five fields were required; empty Full Name produced `Enter your full name (2 to 120 characters).`; a valid submission delivered a real email to the local SMTP capture; a wrong code was rejected (`attemptsRemaining: 4`); the correct code activated the account; duplicates returned `Email already registered` and `Username already taken`.
- Two independently registered users (`Trupti Browser`/`truptibrowser1126b1` and `Aarav Browser`/`aaravbrowser1126b2`) each saw only their own saved name in the dashboard greeting. Existing `test3@example.com` still signed in and kept its saved profile name.
- Local SMTP used loopback only with a throwaway sender and process-scoped environment variables. No credential, OTP value or captured email was written into the project, printed to application logs, or shown in the UI/API.
- Final cleanup restored the exact baseline counts and all six triggers; audit row `deletion_id 16` remains intact.

---

## 6. Catalogue, SIP timeline and NAV work

**Status note:** This section records the 2026-11-27 catalogue/SIP round. SIP-specific behavior and counts below are historical; section 10 is authoritative for the simplified 2026-11-28 workflow.

### Implemented
- `backend/routes/stock_routes.py`: readable `displayName`/`displaySector`/`fundHouse` fields, normalized sector facets, friendly AMC conditions, alphabetical sorting by fund house/scheme/code, and separate rows for genuine exchange duplicates and distinct MF plans/options.
- `backend/routes/sip_routes.py`: SIP enrichment, generated monthly timeline, explicit `PAID`/`UNPAID`/`SKIPPED`/`PENDING` states, signed BUY/SELL aggregation, audited corrections, and official-NAV-first month confirmation.
- `backend/amfi_nav_service.py`: strict scheme/plan/option matching, dated historical lookup, cache/status writes, ambiguity rejection and honest unavailability messages.
- `backend/migrate_sip_timeline.py`: additive migration only; executed successfully with ledger count `13`.
- `backend/routes/settings_routes.py`: corrected the settings response key from `date_format` to `dateFormat`.
- `backend/test_catalogue_sip_features.py`: new regression suite with baseline holding snapshot and cleanup that removes only rows it created.
- `src/pages/Stocks.jsx`: name-first catalogue rows, secondary symbols, readable sector selector and clear filter chips.
- `src/pages/MutualFunds.jsx`: fund catalogue grouped/filtered by fund house, SIP creation by scheme/monthly amount/start month, and timeline/payment/correction/history/details modals.
- `src/pages/Markets.jsx`: popular mutual funds grouped by fund house instead of by AMC codes.
- `src/context/AppContext.jsx`: mapped display fields and SIP timeline/NAV/correction API wrappers.
- `src/utils/assets.js`: prefers `displayName` and `fundHouse` for portfolio/watchlist views.
- `src/index.css`: corrected primary-name/secondary-symbol typography hierarchy.

### Tested
- `backend/test_catalogue_sip_features.py` — 21 assertions, 0 failures. It covers readable names, preserved NSE/BSE duplicates, normalized sectors, distinct Kotak schemes, strict AMFI matching, automatic unpaid timeline months, manual paid units, audited correction, skipped month, and retained transaction history.
- Full final backend rerun after all later work: **481 checks, 0 failures**, including the new suite.
- `npm run lint`, `npm run build` and `npm run test:greeting` passed after the final frontend edits.
- Real browser verification described in section 2 confirmed the catalogue hierarchy, fund-house grouping, SIP timeline, official NAV lookup, unavailable NAV messaging and a clean console after the modal fix.
- Final cleanup and integrity check restored all baseline counts, all six triggers and the original deletion audit row.

### External configuration and honest limits
- Email OTP verification is paused by default; restoring it requires deployer-provided SMTP credentials. The later admin setup added `ADMIN_EMAIL` / `ADMIN_PASSWORD` to `backend/.env` only, and no admin secret is present in frontend code.
- AMFI availability is external. The app does not fabricate prices or NAVs when AMFI is unreachable or a dated NAV was never published.
- SIP plans are local records with automatically generated monthly instalment rows; no bank mandate, auto-debit, brokerage order or real payment is performed. Only the user’s explicit confirmation creates a local BUY record after official NAV is available.
- Unpaid elapsed months are never backfilled as paid. Corrections are new audited transactions, not edits to immutable history.

---

## 7. OTP pause and administrator console

### Root cause and design
- OTP delivery depended on SMTP credentials that are intentionally not configured locally. Rather than fake delivery, verification is now explicitly paused: registration creates a usable verified customer session and the OTP endpoints stay registered with an honest “not required” response.
- Customer and administrator accounts share the existing `investor` table so there is no duplicate identity store. A single additive `role` column distinguishes them; role is never accepted from a registration payload.
- Every admin page and API is protected on the backend. The JWT role claim is supplemented by a live database role check, so demotion or deactivation cannot be bypassed with an old token.

### Exact files changed
| File | Change |
| --- | --- |
| `backend/config.py` | Added `EMAIL_VERIFICATION_REQUIRED`, default `false`. |
| `backend/.env.example` | Documented verification pause and initial-admin environment variables. |
| `backend/routes/auth_routes.py` | Paused OTP registration, explicit `410` OTP responses, role in tokens/public user/`me`, config status response. |
| `backend/auth.py` | Role JWT claim, live role request context, `admin_required` decorator. |
| `backend/migrate_admin_role.py` | Additive `investor.role` migration and `admin_role_v1` ledger. |
| `backend/setup_admin.py` | Secure one-time administrator creation using env values or hidden prompt. |
| `backend/routes/admin_routes.py` | Guarded statistics, user list/detail/search and status-control APIs with no sensitive fields. |
| `backend/app.py` | Registered the admin blueprint under `/api/admin`. |
| `backend/test_admin_rbac.py` | New 37-check paused-OTP, RBAC, statistics and user-management suite. |
| `backend/test_part1_otp.py`, `backend/test_registration_email.py`, `backend/test_part3_features.py` | OTP suites explicitly enable and restore verification mode. |
| `src/context/AuthContext.jsx` | Role state, separate customer/admin sign-in methods and immediate-session registration. |
| `src/App.jsx` | Hash routes and role-based admin access guard. |
| `src/pages/AdminLogin.jsx`, `src/pages/AdminDashboard.jsx`, `src/pages/AdminUsers.jsx`, `src/components/AdminShell.jsx` | New isolated admin UI using existing design-system classes. |
| `src/pages/Auth.jsx` | Conditional OTP flow and customer-login link to Admin Login. |
| `src/index.css` | Success progress-bar styling for the admin status card. |

### Tested and external configuration
- `backend/test_admin_rbac.py`: **37 passed, 0 failed**; full backend rerun: **481 checks, 0 failures**. `compileall`, lint, build and greeting checks passed.
- Real browser checks: admin login, DB-derived dashboard, user search/details, anonymous `401`, customer `403`, immediate registration, existing customer login, admin access-denied page and feature-page continuity; no final console errors.
- The administrator password is supplied only from the private `backend/.env` at setup time; only its bcrypt hash is stored in the database. No frontend code, route response or log contains it. Re-enable OTP only with deliberate SMTP configuration; no Resend/SMTP/DNS setup was performed.

---

## 8. Production deployment readiness (2026-11-27)

**Deployment status:** deployment-ready configuration and runbook only. InvestIQ is **not publicly deployed** from this workspace; publishing requires the deployer’s server, database, domain, DNS and TLS credentials. See `docs/05_deployment_guide.md` for the full runbook.

### 8.1 Implemented features

- **Production backend behavior:** `APP_ENV`, `FLASK_DEBUG`, `FORCE_HTTPS`, `HSTS_MAX_AGE`, `MAX_CONTENT_LENGTH_MB` and `TRUSTED_PROXY_COUNT` are read from the environment. Production fails closed if the development JWT secret is still present.
- **Safe errors and headers:** JSON responses replace HTML stack traces for HTTP and unexpected errors; details stay in server logs. Security headers and HSTS are emitted, and CORS origins are trimmed and never credentialed.
- **Production entry point:** `backend/wsgi.py`, `backend/requirements-prod.txt`, the systemd template and the Nginx TLS/same-origin `/api` proxy template replace the Flask development server for public use.
- **Database operations:** `backend/migrate_all.py` runs all additive, ledger-guarded migrations in order. `backend/verify_deployment.py` is a read-only schema/ledger/trigger/admin check. `backend/recover_admin.py` provides a dry-run and a confirmation-gated sole-admin password recovery without creating a second admin.
- **Secrets and source hygiene:** hardcoded DB credentials were removed from migration/import scripts; `.gitignore` excludes `.env`, private SQL backups and Python bytecode. No password, hash, admin credential or DB password exists in frontend code, logs or API responses.
- **Frontend/environment:** root `.env.example` documents `VITE_API_URL` and `VITE_API_TARGET`; `src/api.js` normalizes trailing slashes; the Vite dev/preview proxy uses the configurable target. A global `ErrorBoundary` prevents a single page render bug from blanking the app.
- **Account safety:** registration still ignores submitted roles, OTP remains explicitly paused with `410` responses, and admin authorization is rechecked against the live database role on every request.

### 8.2 Actual test results

- Full backend rerun: **481 checks, 0 failures** — `test_api.py` 71, `test_part1_otp.py` 33, `test_registration_email.py` 35, `test_part2_valuation.py` 65, `test_part3_features.py` 93, `test_safe_deletion.py` 74, `test_settings.py` 52, `test_catalogue_sip_features.py` 21, `test_admin_rbac.py` 37.
- `python -m compileall -q backend` — passed.
- `python migrate_all.py` — completed with the existing ledger entries; no destructive schema operation.
- `python verify_deployment.py` — `OK`; counts were `investors 11`, `administrators 1`, `stocks 16938`, `transactions 17`, `holdings 10`, `dividends 3`, `sips 0`, `goals 1`, `price entries 3`.
- Recovery dry run — verified password policy and sole-admin identity; no data changed.
- `GET /api/health` — `{"status":"ok"}`.
- `npm run lint` — passed with warnings only (React `set-state-in-effect` / Fast Refresh advisories). `npm run build` — passed (`891.65 kB` JS, `239.67 kB` gzip, one non-blocking chunk-size warning). `npm run test:greeting` — 7 assertions passed.
- In-app browser at 1000×700: all 14 customer pages opened with correct titles, no error-boundary text, no horizontal overflow and no console errors after fresh load. Existing customer `test3@example.com` still signed in and showed the time-aware greeting `Good evening, Test User!`.
- Registration through the real form created a verified customer, landed directly on the dashboard with no OTP screen, and `/api/auth/me` reported `role: INVESTOR`.
- Temporary admin signed in through the dedicated admin form; DB-derived dashboard, user list, `trupti` search (one result) and detail modal worked. The detail modal exposed no password, hash, OTP or token fields.
- RBAC: customer token → `403` on `/api/admin/stats`; anonymous → `401`; customer visiting `#/admin` saw the restricted-area page; anonymous visiting `#/admin/users` saw the admin login form.
- Headless Chrome at 1440×900, 768×1024 and 390×844: 42/42 page/viewport combinations rendered with 0 horizontal body overflow and 0 console errors.
- Cleanup after all browser and API tests: temporary admin/customer and test rows removed. Final integrity shows 10 customers + 1 admin, all `ACTIVE`, 0 temporary accounts, 0 `current_price` rows, all three metadata tables empty, all six triggers present, and audit IDs `16`, `29`–`33` preserved.

### 8.3 Remaining bugs/limitations

- InvestIQ is not live. No hosting account, server, database, domain, DNS or TLS certificate was provisioned here.
- The built JS bundle is larger than Vite’s 500 kB advisory threshold. It is a performance warning, not a functional failure; code splitting is a future optimization.
- JWTs are stored in browser `localStorage`, so a future XSS flaw could steal a session. Strict CSP/XSS hygiene is required; HttpOnly cookie migration is a separate hardening project.
- No global login rate limiter is included. Use a trusted proxy/WAF or Flask-Limiter before broad public exposure.
- Existing seeded demo accounts use weak local passwords. Rotate or remove them before public exposure without deleting real customer history.
- No scheduled backups, log shipping, uptime alerts or CI/CD are configured here; they are deployment-platform responsibilities.
- OTP verification remains paused by design, and no Resend/SMTP/DNS email setup was performed.
- Two transient development-only observations occurred and were not reproducible on fresh reload: a Vite hot-module-reload error while the ErrorBoundary was added (`useAuth must be used within AuthProvider`), and one stale `401` from an admin page fetch during the instant between sign-out and re-render. Final fresh-load checks were clean.

### 8.4 Production config still required

- `backend/.env` from `backend/.env.example`: `APP_ENV=production`, `FLASK_DEBUG=false`, strong `SECRET_KEY`, private DB host/user/password/name, exact `CORS_ORIGINS`, `TRUSTED_PROXY_COUNT=1`, `FORCE_HTTPS=true`, `HSTS_MAX_AGE=31536000`, `MAX_CONTENT_LENGTH_MB=8`, `EMAIL_VERIFICATION_REQUIRED=false`, and one-time `ADMIN_EMAIL`/`ADMIN_PASSWORD` injected as secrets.
- Root `.env` before building: `VITE_API_URL=/api` and `VITE_API_TARGET=http://127.0.0.1:5000` for the recommended same-origin Nginx layout. For a separate API domain, use the absolute HTTPS API URL and matching backend `CORS_ORIGINS`, then rebuild.
- A Linux host with Python 3 venv, MySQL 8, Nginx, a private DB user, DNS records, a TLS certificate, systemd, encrypted scheduled backups, log rotation and monitoring.
- The single administrator password must be provided securely at setup time and kept only in the private environment; recovery requires the explicit `RESET` confirmation.

### 8.5 Exact steps to publish online

1. Provision the Linux server, private MySQL 8 database and least-privilege DB user. Do not copy the local private `backend/.env` or SQL backups.
2. Point DNS A/AAAA/CNAME records at the server and wait for propagation.
3. Copy the repository to `/srv/investiq` and create `backend/.env` from the template with production values.
4. Restore a known-good database dump if starting on a fresh host. Never run the legacy `database/01_schema.sql` on an existing deployment.
5. From `backend/`, run `python migrate_all.py`, then `python verify_deployment.py`.
6. Run `python setup_admin.py` once with secret-injected administrator credentials; keep the password out of shell history, source code and chat.
7. Install `backend/requirements-prod.txt` in a venv, install `deploy/investiq.service.example` as a systemd unit, and start Gunicorn on `127.0.0.1:5000`.
8. Create the root `.env` with `VITE_API_URL=/api`, run `npm ci && npm run build`, and publish `dist/` to `/var/www/investiq/dist`.
9. Install `deploy/nginx.conf.example` with the real domain and certificate paths, run `sudo nginx -t`, issue the certificate with Certbot, and reload Nginx.
10. Confirm `https://<your-domain>/api/health` returns `{"status":"ok"}`.
11. Smoke-test customer registration/login, admin login, `401`/`403` role denial, major customer pages, admin user search/details and browser console/backend logs.
12. Rotate weak seeded demo accounts, enable encrypted scheduled backups, log rotation and monitoring, and only then announce the site.

### 8.6 502 Bad Gateway incident and fix (2026-11-27)

- **Root cause:** the Flask development server process on `127.0.0.1:5000` had stopped. Vite was still running on port 5173 and proxying `/api` to that dead target, so the proxy returned a generic `502 Bad Gateway` for every login/API request. MySQL, the admin account, the password hash and the JWT logic were all healthy.
- **Fix:** restarted the backend with a detached process and confirmed both `http://127.0.0.1:5000/api/health` and `http://127.0.0.1:5173/api/health` return `{"status":"ok"}`. The proxy target (`vite.config.js`, default `http://127.0.0.1:5000`) and frontend base URL (`/api`) were correct; no `.env` file was overwritten.
- **Clearer errors:** `src/api.js` now converts network failures and `502`/`503`/`504` responses into “Backend service is unavailable. Please try again in a moment.” instead of showing the raw Bad Gateway text. This was verified by stopping the backend, observing the friendly message in the admin form, restarting the backend and logging in successfully again.
- **Admin login:** verified `admin@investiq.local` is `ACTIVE`, `role='ADMIN'`, `email_verified=1`, exactly one admin exists, and login with the private `ADMIN_PASSWORD` from `backend/.env` returns an `ADMIN` token. Browser login redirected to `#/admin` / “Admin Dashboard”; `/api/admin/stats` returned `200`. No password reset was needed.
- **Customer login/RBAC:** existing customer `test3@example.com` logged in through the browser, `/api/auth/me` returned `role: INVESTOR`, admin API with that token returned `403`, and the customer visiting `#/admin` saw the restricted-area page. Invalid credentials returned `401`.
- **Regression results:** full backend suite 481 checks, 0 failures; lint passed with warnings only; production build passed at `891.65 kB` / `239.67 kB` gzip. Cleanup removed only test-suite-created rows, restoring the baseline of 10 customers + 1 admin, 17 transactions, 10 holdings, 3 dividends, 1 goal, 3 price entries and all six immutable triggers.

---

## 9. Historical trades and customer password recovery (2026-11-28)

### 9.1 Root causes

- The database trigger `trg_transaction_before_insert` contained a `SIGNAL SQLSTATE '45000'` when `NEW.transaction_date < MAX(transaction_date)` for the same `(portfolio_id, stock_id)`. This blocked any correction or late entry of an older BUY/SELL even though the ledger, holdings and realised P&L could be recalculated correctly.
- There was no customer-facing password recovery. Registration OTP remained deliberately paused, and the administrator recovery script must never be used for a customer or expose an admin credential through the web app.

### 9.2 Backup and migration safety

- A private pre-change SQL backup was created before any schema or trigger change: `C:\Users\HP Laptop\AppData\Local\Temp\opencode\backups\investiq_pre_forgot_password_20261128_071101.sql` (6,391,918 bytes). It was not modified or committed to the frontend.
- `migrate_historical_trades.py` read the exact trigger DDL with `SHOW CREATE TRIGGER`, stored it as `trg_transaction_before_insert_before_historical_trade_fix` in `schema_change_backup`, removed only the `ORDER_BLOCK`, recreated the same trigger name, and recorded ledger `historical_trade_order_v1`. The other five immutable triggers were untouched.
- `migrate_password_reset.py` added `password_reset_token`, `password_reset_request_audit` and ledger `password_reset_v1` additively. No table was dropped, no user or financial row was deleted, and `database/01_schema.sql` was not run.
- `migrate_all.py` ran all ledger-guarded migrations successfully. `verify_deployment.py` returned `OK: required schema, ledgers, triggers and administrator are present`.
- `cleanup_test_rows.py` was strengthened to rebuild derived holdings after deleting TST test rows, preventing stale transactions from reappearing through a later trade-triggered rebuild.

### 9.3 Implemented: historical BUY/SELL trades

- The date-order restriction alone was removed from `trg_transaction_before_insert`. Every other validation in that trigger remains, including the positive-quantity check and the immediate SELL quantity guard.
- `deletion_service.fetch_transactions()` reads active trades in `(DATE(transaction_date), transaction_id)` order. `replay()` recomputes quantity, weighted-average purchase cost, realised P&L and per-trade P&L chronologically. `validate_new_trade()` tests the candidate against the full ledger before insert.
- A backdated BUY or SELL is accepted when it is financially valid. A SELL is rejected when the investor did not hold enough units on the selected date, and a backdated trade is rejected if it would invalidate any later SELL.
- Same-date trades are ordered by immutable auto-increment ID; a newly recorded trade receives the next ID and is applied after earlier same-date entries. Transaction IDs, audit history and immutable triggers are preserved.
- `routes/transaction_routes.py` and `routes/sip_routes.py` call the same validator and rebuild derived holdings after accepted changes. Purchase price, selling price and current manual price remain separate; a price edit never changes average cost.
- API portfolio responses and valuations use the chronological replay. The stored `transaction.realized_pnl` column remains a legacy snapshot because `trg_transaction_before_update` correctly blocks edits to immutable transaction rows.

### 9.4 Implemented: customer password recovery

- The customer login shows a visible **Forgot Password?** link. The dedicated administrator login does not; no admin recovery link or reset capability was added.
- New public endpoints: `POST /api/auth/forgot-password`, `POST /api/auth/reset-password/check` and `POST /api/auth/reset-password`.
- Requests are role-scoped to `UPPER(role)='INVESTOR'`, `account_status='ACTIVE'` and `email_verified=1`. Unknown emails and administrator emails receive the same neutral `202` body as eligible customers; no token is created for them.
- The raw token is generated with `secrets.token_urlsafe(32)` and placed only in the email link fragment. The database stores an HMAC-SHA256 lookup hash and a bcrypt verification hash, never the raw token. Tokens expire after exactly 15 minutes and are single-use.
- Reset lookup requires both the HMAC match and bcrypt verification. Wrong attempts are capped (`PASSWORD_RESET_MAX_ATTEMPTS=5`) with a 15-minute lock. Resend cooldown is 60 seconds; request caps are 3 per email and 10 per IP in a 900-second window.
- A successful reset consumes the token, invalidates other outstanding tokens, writes a new bcrypt password hash, sets `password_changed_at`, increments `token_version`, and revokes existing JWTs. The frontend clears its local session after success.
- Delivery prefers the Resend HTTPS API and falls back to the existing SMTP relay. If neither is configured, the API returns a clear `503` with `delivered: false` and never claims an email was sent. Per-recipient delivery failure also returns `503` and invalidates the just-created token.
- No token, password hash, admin secret, Resend key or SMTP password appears in frontend code, logs or API responses. Registration OTP remains disabled (`EMAIL_VERIFICATION_REQUIRED=false`) and registration still creates a verified account immediately; `/verify-otp` and `/resend-otp` remain explicitly paused.

### 9.5 Files changed in this round

| File | Change |
| --- | --- |
| `backend/migrate_historical_trades.py` | Ledger-guarded trigger replacement, exact old DDL backup and chronological holdings rebuild. |
| `backend/migrate_password_reset.py` | Additive reset token/audit tables and `password_reset_v1` ledger. |
| `backend/migrate_all.py` | Registered both migrations in the safe deployment sequence. |
| `backend/verify_deployment.py` | Verifies the new ledgers, tables, all six triggers and the administrator. |
| `backend/deletion_service.py` | Chronological fetch/replay, prospective-trade validation, available-units check on the selected date and holdings rebuild. |
| `backend/routes/transaction_routes.py` | Validates every BUY/SELL against the full ledger before insert and rebuilds holdings. |
| `backend/routes/sip_routes.py` | Applies the same validation and rebuild to SIP-generated trades. |
| `backend/routes/auth_routes.py` | Forgot/check/reset endpoints, neutral responses, role scoping, rate limits, token lifecycle and JWT revocation. |
| `backend/email_service.py` | Resend/SMTP reset-email delivery with honest configuration and delivery errors. |
| `backend/config.py` | Reset expiry fixed at 15 minutes; documented cooldown, rate, attempt and lock defaults. |
| `backend/.env.example` | Placeholder-only password-recovery configuration. |
| `backend/cleanup_test_rows.py` | Rebuilds derived holdings after removing test fixtures. |
| `backend/test_historical_trades.py` | 38-check historical-order suite including trigger preservation. |
| `backend/test_forgot_password.py` | 62-check reset-flow suite including invalid, expired, reused, locked and rate-limited tokens. |
| `src/pages/Auth.jsx`, `src/App.jsx` | Customer **Forgot Password?** link and public hash routes. |
| `src/pages/ForgotPassword.jsx`, `src/pages/ResetPassword.jsx` | Neutral request confirmation and reset form with checking/success/invalid/expired/error states. |
| `src/components/AuthBackdrop.jsx`, `src/components/authImages.js` | Shared auth background extracted for the recovery pages. |

### 9.6 Tested: actual results (2026-11-28)

- `python -m compileall -q backend` — passed.
- All 11 backend test files passed with **0 failures** from a clean database state: `test_admin_rbac.py` 37, `test_api.py` 71, `test_catalogue_sip_features.py` all assertions, `test_forgot_password.py` 62, `test_historical_trades.py` 38, `test_part1_otp.py` 33, `test_part2_valuation.py` 65, `test_part3_features.py` 93, `test_registration_email.py` 35, `test_safe_deletion.py` 74, `test_settings.py` 52. That is 560 explicit PASS checks plus the catalogue/SIP assertion suite, with no FAIL lines (before the simplified SIP suite; see section 10).
- `test_historical_trades.py` verified: backdated BUY accepted; backdated SELL accepted when units existed on that date; oversell rejected; a backdated trade that would invalidate a later SELL rejected; same-date ordering and P&L; unique preserved IDs; purchase/sale/current price separation; and all six triggers restored after cleanup.
- `test_forgot_password.py` verified: identical neutral responses for unknown/admin/customer emails; no email to admins; 503 with actionable guidance when unconfigured; HMAC lookup hash and bcrypt token hash; no raw token in a response; exact 15-minute expiry; invalid/expired/reused/locked tokens; successful bcrypt password change; old-password rejection; new-password login; pre-reset JWT revocation; cross-user and admin isolation; honest delivery failure with token invalidation; cooldown and per-email rate cap.
- `python migrate_all.py` — completed with the existing ledger entries; no destructive operation.
- `python verify_deployment.py` — `OK`; counts at that point: `investors 11`, `administrators 1`, `stocks 16938`, `transactions 17`, `holdings 7`, `dividends 3`, `sips 0`, `goals 1`, `price entries 3`. Holdings are 7 because the chronological replay removed stale derived rows left by previously deleted trades; no real transaction or audit row was removed by the migration. The later simplified-SIP round preserved one real SIP; see section 10.
- `GET /api/health` and the Vite `/api/health` proxy both returned `200 {"status":"ok"}` after the backend restart.
- `npm run lint` — completed with warnings only; no errors and no warning in the new recovery pages. `npm run build` — passed (`903.22 kB` JS, `241.20 kB` gzip, one non-blocking chunk-size warning).
- Real browser verification: customer login showed **Forgot Password?**; admin login did not; an unconfigured recovery request showed the exact 503 guidance and no token in the API body; reset links were correctly reported invalid; a token added through in-app hash navigation was detected after a hash-change-handler fix found during this check; no console errors on the recovery pages.

### 9.7 Limitations and residual risk

- InvestIQ is **not publicly deployed**. No hosting account, server, production database, domain, DNS record or TLS certificate was provisioned in this workspace.
- No real Resend or SMTP credentials are configured locally. The unconfigured `503` path was verified; actual inbox delivery must be smoke-tested by the deployer with a verified sender and a real mailbox.
- Neutral confirmation bodies are identical, but delivery timing can still differ between eligible and ineligible addresses. A trusted proxy/WAF and uniform server-side timing controls are advisable before broad public exposure.
- A failed provider send invalidates the generated token; the customer must wait for the cooldown and request a fresh link.
- Stored `transaction.realized_pnl` remains a legacy snapshot for immutable rows; authoritative values are recomputed by the API from the active chronological ledger.
- JWTs remain in browser `localStorage`; a future XSS flaw could steal a session. Server-side `token_version` revocation limits reset-related exposure but does not replace strict CSP/XSS hygiene.
- There is still no global login rate limiter, automated backup schedule, log shipping or alerting. Existing seeded demo accounts use weak local passwords and must be rotated or removed before public exposure.
- The built JS bundle exceeds Vite's 500 kB advisory threshold; this is a performance warning, not a functional failure.

### 9.8 Production configuration still required

- In private `backend/.env`, configure `APP_ENV=production`, `FLASK_DEBUG=false`, a strong `SECRET_KEY` of at least 32 bytes, exact `CORS_ORIGINS`, `TRUSTED_PROXY_COUNT`, `FORCE_HTTPS=true`, `HSTS_MAX_AGE`, the private DB credentials, `EMAIL_VERIFICATION_REQUIRED=false`, and the one-time `ADMIN_EMAIL`/`ADMIN_PASSWORD` secrets.
- Configure **one** reset delivery method: `RESEND_API_KEY` plus a verified `PASSWORD_RESET_FROM` domain, or `SMTP_HOST`, `SMTP_PORT`, `SENDER_EMAIL` (or `PASSWORD_RESET_FROM`), optional `SMTP_USERNAME`/`SMTP_PASSWORD` and `SMTP_USE_TLS`.
- Set `PASSWORD_RESET_BASE_URL` to the public HTTPS hash route, for example `https://<your-domain>/#/reset-password`. The token must remain in the fragment; do not move it into a query parameter that reaches server logs.
- Keep the default recovery limits or tune `PASSWORD_RESET_RESEND_COOLDOWN_SECONDS`, `PASSWORD_RESET_MAX_REQUESTS_PER_EMAIL`, `PASSWORD_RESET_MAX_REQUESTS_PER_IP`, `PASSWORD_RESET_RATE_WINDOW_SECONDS`, `PASSWORD_RESET_MAX_ATTEMPTS` and `PASSWORD_RESET_LOCK_MINUTES` deliberately. Add proxy/WAF rate limiting for login and recovery endpoints.
- Rebuild the frontend only after setting root `VITE_API_URL=/api` and `VITE_API_TARGET` for the same-origin layout described in section 8.4.

### 9.9 Publishing

- No public deployment was performed and no publish credentials, domain, DNS or TLS were provisioned. The exact runbook remains section 8.5.
- On a deployer-provisioned host: restore a known-good dump, run `python migrate_all.py` and `python verify_deployment.py`, inject admin secrets securely, build the frontend, publish `dist/`, enable HTTPS/HSTS and confirm `/api/health`.
- Smoke-test forgotten-password with a real mailbox before announcing: identical neutral responses, real link delivery, successful reset, old password rejected, new password accepted, pre-reset token rejected, admin email receiving nothing, and `503` with `delivered: false` when the provider is disabled.

---

## 10. Simplified automatic SIP workflow (2026-11-28)

The existing SIP feature was improved in place; no duplicate SIP feature was created. This section records the simplification round. Section 12 is the current source of truth for the final expected-vs-actual SIP calculator round, live preview, browser tests and verification counts; earlier dated sections retain their historical results.

### 10.1 Backup/migration safety

- A private pre-change SQL backup was created before any schema change: `C:\Users\HP Laptop\AppData\Local\Temp\opencode\backups\investiq_pre_sip_simplification_20261128_120730.sql` (6,397,101 bytes). It was not published or committed.
- `backend/migrate_sip_simplified.py` is additive and ledger-guarded (`sip_simplified_v1`). It widens `transaction.price_per_share` to `DECIMAL(14,6)`, widens SIP state IDs (`sip_id`, `transaction_id`) to `BIGINT UNSIGNED`, widens `status` to `VARCHAR(20)`, and adds `nav_status`, `failure_reason` and `confirmed_at` to `sip_instalment_state`.
- Before any `ALTER`, the exact old DDL is saved in `schema_change_backup` as `sip_instalment_state_before_sip_simplification_v1` and `transaction_before_sip_simplification_v1`. No table was dropped or recreated.
- The migration is wired into `backend/migrate_all.py`; `backend/verify_deployment.py` checks the new columns and the `sip_simplified_v1` ledger. Re-running `python migrate_sip_simplified.py` reported already applied.
- A real bug was found and fixed: the project’s `query()` helper passes `DATE_FORMAT` patterns literally, so `%Y-%m` (not `%%Y-%%m`) is required. Doubled percent signs had broken NAV state joins and paid-month counts.

### 10.2 Implemented behavior

- Beginner SIP creation asks only for scheme, monthly amount, a read-only monthly frequency, start month/year, and optional end date and notes. Payment confirmation and correction no longer ask for NAV, NAV date or units.
- Monthly instalments are generated automatically from the start month through the current month or the chosen end date. Current/future months are `UPCOMING`; elapsed unconfirmed months remain `UNPAID`. The explicit states are `PAID`, `UNPAID`, `UPCOMING`, `PENDING`, `FAILED` and `SKIPPED`.
- `CONFIRM_PAYMENT` fetches official historical AMFI NAV server-side. `RETRY_NAV` retries that official lookup. If NAV is unavailable, the API returns HTTP `202` with `pendingNav: true`, leaves the month `PENDING`, stores no units and creates no BUY; the beginner UI stays Pending and does not request manual NAV.
- `MARK_SKIPPED`, `MARK_UNPAID` and `MARK_PENDING` are explicit corrections of non-paid states. `MARK_PAID` with manual NAV and the `/instalment` endpoint remain only as legacy compatibility and are not exposed in the beginner UI.
- Non-business-day valuation uses the last NAV actually published before the requested date, including across month boundaries, and shows the real NAV date with an explicit message. No NAV is fabricated; purchase price and today’s NAV are never used as a past month’s NAV.
- `Units = actual paid amount / applicable official NAV`. Pending NAV never creates fake units. Current value uses the latest actually available official NAV and its real date. Manual asset price is portfolio-only and is never used as a SIP NAV.
- Aggregates count only confirmed paid instalments with available NAV; `PENDING`, `SKIPPED` and `FAILED` months are excluded. Corrections append a reversing SELL and replacement BUY, retaining immutable history and audit rows; no paid month is double-counted as a separate manual transaction.
- The Dashboard has a separate, clearly labelled **SIP Tracking** card with total SIP investment, amount actually paid, accumulated units, latest NAV with actual date/source, current value, profit/loss, return %, next instalment date, status and counters. SIP totals are not mixed into portfolio totals.
- The SIP timeline table uses the logical columns Month | Amount | NAV (actual NAV date/source or explicit `Pending NAV`) | Units | Payment status | Current value, plus Actions. Loading, empty and error states and accessible modals were added.

### 10.3 Exact files changed

| File | Change |
| --- | --- |
| `backend/config.py` | Added configurable `AMFI_HISTORY_URL`, `AMFI_REQUEST_TIMEOUT_SECONDS` and `AMFI_MAX_LOOKBACK_DAYS` settings. |
| `backend/.env.example` | Documented the three AMFI settings with the official endpoint and safe defaults. |
| `backend/amfi_nav_service.py` | Configurable timeout/lookback, last-actually-published NAV backtrack, real NAV date/message and honest unavailability; exact AMFI `SD_ID` scheme-code priority with exact normalized scheme/plan/option scoring to reject misleading live plan labels. |
| `backend/migrate_sip_simplified.py` | New additive, ledger-guarded schema migration with exact old-DDL backups. |
| `backend/migrate_all.py` | Registered the migration in the safe deployment sequence. |
| `backend/verify_deployment.py` | Checks the new columns and `sip_simplified_v1` ledger. |
| `backend/routes/sip_routes.py` | Simplified creation/confirmation/correction actions, automatic month generation, server-side official NAV, pending/retry states, explicit corrections, honest timeline/counters, legacy-only manual paths and literal `%Y-%m` month joins. |
| `backend/routes/export_routes.py` | SIP history CSV aligned with the new timeline fields and signed BUY/SELL records, with literal `%Y-%m` month matching. |
| `backend/cleanup_test_rows.py` | Removes simplified-SIP test state/cache rows while preserving real records. |
| `backend/test_sip_simplification.py` | New 37-check regression suite for the simplified workflow, including exact-code NAV matching and skip-to-unpaid recovery. |
| `backend/test_catalogue_sip_features.py`, `backend/test_part3_features.py`, `backend/test_settings.py` | Updated existing suites for the new columns/statuses and settings keys. |
| `src/pages/MutualFunds.jsx` | Beginner SIP form without NAV/date/units entry, pending/retry UI, timeline columns, counters, loading/empty/error states and accessible modals. |
| `src/pages/Dashboard.jsx` | Separate **SIP Tracking** card with no portfolio-total mixing. |
| `src/context/AppContext.jsx` | SIP summary/timeline/action wrappers for the new API fields. |
| `src/index.css` | Styling for the new SIP tracking/timeline states and modals. |

### 10.4 Actual test results

- `backend/test_sip_simplification.py`: **37 checks** covering migration guard and exact old-DDL backup, exact mocked AMFI NAV, cross-month non-business-day backtrack, unavailable-NAV honesty, wrong-date rejection, exact AMFI scheme-code priority over misleading plan labels, minimal creation, automatic generation, duplicate prevention, `202` pending NAV, official NAV precedence over manual fields, unit calculation, BUY count, failed-ledger validation, skipped state, skip-to-unpaid recovery, non-business-day actual date, latest official valuation, paid-only returns, next date/status, and audited correction with reversal/replacement and signed CSV exports.
- Final backend rerun after the changes: **12/12 test files passed with 0 failures** — `test_admin_rbac.py` 37; `test_api.py` 71; `test_catalogue_sip_features.py` all assertions; `test_forgot_password.py` 62; `test_historical_trades.py` 38; `test_part1_otp.py` 33; `test_part2_valuation.py` 65; `test_part3_features.py` 93; `test_registration_email.py` 35; `test_safe_deletion.py` 74; `test_settings.py` 52; `test_sip_simplification.py` 37. That is 597 explicit PASS checks plus the catalogue/SIP assertion suite. One newly added skip-recovery assertion initially ran before the skipped-count assertion; it was reordered and the full suite was rerun clean.
- `python -m compileall -q backend` — passed after the final Python edit. `python migrate_sip_simplified.py` — reported already applied. `python verify_deployment.py` — passed with final counts `investors 11`, `administrators 1`, `stocks 16938`, `transactions 17`, `holdings 7`, `dividends 3`, `sips 1`, `goals 1`, `price entries 3`, `nav cache 0`, `nav status 0`. Holdings are 7 because chronological replay removed stale derived rows left by previously deleted trades; `sips 1` is the single preserved real SIP, not a test row.
- Preserved SIP: `sip_id 139`, investor `8`, portfolio `11`, stock `7907`, ₹1000 monthly, start `2026-03-01`, end `2026-11-30`, `ACTIVE`, with no state rows or linked transactions.
- `npm run lint` — completed with warnings only and no errors after the final frontend edit; the new SIP status-cell `jsx-key` warning was fixed. `npm run build` — passed (`dist/assets/index-DFflY1U4.js` 912.43 kB / 243.88 kB gzip, CSS 41.45 kB / 8.57 kB gzip, one non-blocking chunk-size warning).
- Final health recheck: `http://127.0.0.1:5000/api/health` and `http://127.0.0.1:5173/api/health` both returned `200 {"status":"ok"}` after the last backend restart. During an intentional outage check, the Vite proxy returned `502` and the UI showed the exact message `Backend service is unavailable. Please try again in a moment.`; after restart the fresh console was clean.

### 10.5 Remaining limitations/configuration

- InvestIQ is **not publicly deployed**; no hosting account, server, production database, domain, DNS or TLS certificate was provisioned in this workspace.
- AMFI availability and latency are external. If the official dated NAV endpoint is unreachable, months remain `PENDING` with `pendingNav: true` until `RETRY_NAV` succeeds; no offline or fabricated NAV is substituted. Live AMFI history responses took roughly **6.5–7.5 seconds per date**, so a confirmation/retry with up to 10 days of lookback could take about **70 seconds**. This is a real usability limitation on a slow connection, not a fabricated result.
- Live AMFI plan/option labels can be inconsistent. The matcher now gives an exact AMFI `SD_ID` scheme code priority and scores exact normalized scheme/plan/option names at 100; the earlier false “more than one matching plan/option” result for scheme code `153753` was superseded by this fix and a live retry succeeded.
- No real Resend or SMTP credentials are configured locally. Forgot-password still returns the explicit `503` guidance when unconfigured, and OTP verification remains paused.
- Existing seeded demo accounts use weak local passwords and must be rotated or removed before public exposure.
- Configure `AMFI_HISTORY_URL`, `AMFI_REQUEST_TIMEOUT_SECONDS` and `AMFI_MAX_LOOKBACK_DAYS` in private `backend/.env` (defaults/template in `backend/.env.example`), along with the production secrets and settings in sections 3 and 8.4. The verified local values are `AMFI_HISTORY_URL=https://www.amfiindia.com/api/nav-history`, `AMFI_REQUEST_TIMEOUT_SECONDS=20` and `AMFI_MAX_LOOKBACK_DAYS=10`.
- The built JS bundle still exceeds Vite’s 500 kB advisory threshold; this is a non-blocking performance warning.

### 10.6 Final browser verification after the NAV matcher fix (2026-11-28)

- The in-app Chromium user `test3@example.com` created a temporary SIP for Kotak Active Momentum Fund, AMFI code `153753`, ₹1,000 monthly from September 2026. The creation modal exposed only the scheme picker, monthly amount, read-only monthly frequency, start month/year and optional end date/notes; it did not ask for NAV, NAV date or units.
- The timeline showed Month, Amount, NAV, Units, Payment status, Current value and Actions, counters for all six states, the explanatory NAV text, next instalment date, and the latest official NAV with its real date/source. A visible `Loading timeline…` state appeared while the timeline was fetched.
- Before the matcher fix, confirming September returned HTTP `202` with `PENDING` / `PENDING_NAV`, no units and no BUY transaction. After the exact-code fix, **Retry** returned HTTP `201` with `status: PAID`, official NAV `11.192`, real NAV date `2026-09-01`, source `AMFI`, message `Payment confirmed without processing any bank debit`, units `1000 / 11.192 = 89.3495`, current value `₹974.27` and return `-2.57%` at that valuation. No SIMULATED or manual NAV was used.
- The correction modal accepted only amount and notes. Correcting September to ₹1,100 produced `98.2845` units and a current value of `₹1,071.69` with profit/loss `−₹28.31 (-2.57%)`. The SIP history modal showed three signed records: the original BUY `SIP-178-2026-09`, reversing SELL `SIP-CORR-178-2026-09-47465fa4ba-REV`, and replacement BUY `SIP-CORR-178-2026-09-47465fa4ba-NEW`. Immutable transaction history was retained.
- Duplicate prevention was visible: the paid September row offered only **Correct**, not **Confirm**; the backend suite separately verified that a second `CONFIRM_PAYMENT` returns HTTP `409` with `duplicate: true`.
- October was marked **Skipped** with no BUY, then returned to **UNPAID** with no BUY; the status message and counters updated in the timeline. This followed the backend fix that lets a `SKIPPED` month expose the unskip action.
- Light and Dark themes were toggled in Settings and verified by `document.documentElement.dataset.theme`, stored preference and computed body background (`rgb(248, 250, 252)` / `rgb(11, 17, 32)`). The timeline dialog had `role="dialog"`, `aria-modal="true"`, a labelled title, focus inside the dialog and a horizontally scrollable table wrapper.
- A separate headless Chrome run covered **84 combinations** (14 customer pages × desktop 1440×900, tablet 768×1024 and mobile 390×844 × Light and Dark): 0 horizontal body overflows, 0 console errors, 0 error boundaries, 0 failed page clicks and 0 wrong applied themes.
- Empty states were verified: searching the fund catalogue for a nonexistent scheme showed `No schemes match these filters.` and `Fund catalogue (0)`; after cleanup the dashboard showed `No SIPs yet. Create a SIP to track instalments, units and NAV here.` An initially observed `Fund catalogue (0)` immediately after navigation was only the pre-fetch placeholder: once the authenticated request completed, it showed `Fund catalogue (14,245)` with 14,245 schemes. No catalogue data was lost.
- Final cleanup removed only browser-created SIP `178`, its two instalment-state rows, three SIP transactions and the single `code:153753` NAV cache/status pair. A deleted-row JSON snapshot was saved outside the project, derived holdings were rebuilt, and all six immutable triggers were restored verbatim. The first cleanup helper selected the wrong `SHOW CREATE TRIGGER` column and left the triggers dropped; they were immediately restored from the verified pre-SIP backup and `verify_deployment.py` passed afterwards. Final counts were restored to `transactions 17`, `holdings 7`, `sips 1`, `nav cache 0`, `nav status 0`; SIP `139` is unchanged. Fresh browser reloads after the restart showed no console errors.
- No token, password hash, admin secret, Resend key, SMTP password, private backup or raw NAV fixture was exposed in frontend code, logs or API responses.

## 11. Explicit SIP expected-vs-actual calculations and historical valuation (2026-11-28)

This round fixed the **existing** SIP calculation and tracking in place. No second SIP system, mirrored table or duplicate persisted schedule was created. `backend/sip_calculation.py` is now the single pure calculation source, and the API, CSV export and UI all consume its output.

### 11.1 Backup and migration safety

- A fresh private pre-change SQL backup was taken before any edit in this round: `C:\Users\HP Laptop\AppData\Local\Temp\opencode\backups\investiq_before_sip_calculation_20261128_221508.sql` (**6,403,943 bytes**). It was verified and was not published or committed.
- `backend/migrate_sip_calculation.py` is additive and ledger-guarded with `sip_calculation_v1`. It adds only `sip_instalment_state.payment_date`, and saves the exact previous DDL as `sip_instalment_state_before_sip_calculation_v1` in `schema_change_backup`. No table, customer, SIP, transaction, NAV history or audit row was dropped or recreated.
- The migration is registered in `backend/migrate_all.py`. A full `python migrate_all.py` rerun reported every earlier ledger as already applied and `sip_calculation_v1` as already applied. `backend/verify_deployment.py` now requires both the ledger and the `payment_date` column, and it passed after cleanup.
- `python cleanup_test_rows.py` removed only TST* fixtures created by the test scripts, rebuilt derived holdings and restored all six immutable triggers verbatim.

### 11.2 Implemented calculation behavior

- The automatic schedule is computed deterministically by `month_sequence()` from the SIP start month through `date.today()` (or a validated historical as-of date), capped by the end date. Reading a timeline never inserts a payment row; duplicate months are prevented by the existing unique `(sip_id, month)` state key and explicit duplicate-confirmation checks.
- `list_sips`, `get_sip` and `sip_timeline` accept optional `asOfDate`; invalid dates and future dates return HTTP `400`. Historical views hide later month states, later transactions and later NAVs.
- Every SIP now exposes scheduled months, expected investment, paid months, actual invested, pending amount, skipped months/amount, failed months/amount, unpaid and upcoming months, total units, latest official NAV with its real date/source, current value, profit/loss and return percentage.
- Only an explicitly `PAID` month contributes invested capital and units. `PENDING`, `SKIPPED`, `FAILED` and `UPCOMING` months never create units or portfolio value. `pendingAmount` is the positive difference between expected and actual; it is not invested money.
- A confirmation records the user-entered **actual payment date** in `payment_date`, uses that date for the BUY and the official NAV lookup, while keeping the scheduled month for aggregation. Corrections preserve the original payment date through reversing SELL + replacement BUY records.
- Official AMFI/AMC NAV remains the only NAV source in the beginner flow. If no applicable published NAV exists, the month remains Pending and units/current value/returns stay null; no manual or simulated fallback is offered. Manual asset price remains portfolio-only.
- Valuation is complete only when at least one paid month produced real units and an official NAV exists on or before the as-of date. Otherwise the UI shows `Valuation pending` / `Not Available` instead of a fabricated number.
- The Dashboard now shows a per-SIP table with fund, monthly amount, start date, expected investment till date, actual invested, total units, current value, profit/loss, next instalment date and `ACTIVE` / `COMPLETED` / `PAUSED` status, followed by explicit calculation metrics. Negative money and percentages use one minus sign.
- The SIP timeline shows expected/actual/payment-date columns, an as-of date selector and the same summary figures. The SIP CSV export adds scheduled count, end date, expected investment, paid count, pending amount, skipped/failed counts, units and latest NAV-compatible totals.

### 11.3 Exact database-backed examples verified

All figures below were produced by `backend/test_sip_simplification.py` against the live MySQL database, with only the official NAV network lookup mocked. They are not hand-calculated UI screenshots.

| Scenario | Verified result |
| --- | --- |
| ₹1,000/month, start `2026-01-15`, as of 2026-11-28 | exactly **11** scheduled months (`2026-01` … `2026-11`), expected investment **₹11,000**; repeated reads still 11 unique months and 0 hidden state rows |
| Mid-month configured date | first due date `2026-01-15`, second `2026-02-15` |
| Eight explicit confirmations | `paidInstallments 8`, actual invested **₹8,000**, units **800** at the verified ₹10 applicable NAV |
| September 2026 marked `SKIPPED` | expected **₹11,000**, actual **₹8,000**, pending **₹3,000**, skipped count **1**, skipped amount **₹1,000**; no BUY for the skipped month |
| Latest official NAV `12.50` dated `2026-11-27`, source `AMFI` | current value **₹10,000**, profit/loss **+₹2,000**, return **25.00%** before correction |
| Duplicate confirmation for January | HTTP `409` with `duplicate: true`; no second BUY |
| Actual payment date | January `paymentDate 2026-01-16` stored in `sip_instalment_state.payment_date`, amount `₹1,000`, status `PAID` |
| Historical view `?asOfDate=2026-06-30` | 6 scheduled/paid months, actual **₹6,000**, NAV `11.00` dated `2026-06-30`, current value **₹6,600**; July–November and the 2026-11-27 NAV are excluded |
| Missing official NAV | confirmation returns HTTP `202`, month stays Pending, `totalUnits 0`, `currentValue null`, `profitLoss null`, `returnPercentage null`, and **0** linked transactions |
| End date `2026-04-30` | Jan–Apr only (4 months); a May action returns HTTP `400` |
| Correction of January to ₹1,200 | actual invested **₹8,200**, units **820**, current value **₹10,250**, signed BUY/SELL ledger net **₹8,200**; original reversal record retained |
| Invalid/future `asOfDate` | both return HTTP `400` with an explicit error |

### 11.4 Exact files changed

| File | Change |
| --- | --- |
| `backend/sip_calculation.py` | New pure, framework-free schedule/summary source (`parse_date`, `month_key`, `add_month`, `installment_date`, `month_sequence`, `summarize`). |
| `backend/migrate_sip_calculation.py` | New additive `sip_calculation_v1` migration for `payment_date` with exact old-DDL backup. |
| `backend/migrate_all.py` | Registered the new migration in the ordered idempotent deployment sequence. |
| `backend/verify_deployment.py` | Requires `payment_date` and the `sip_calculation_v1` ledger. |
| `backend/routes/sip_routes.py` | As-of parsing/validation, payment-date persistence and validation, single calculation path for detail/timeline, signed historical grouping, corrected summary and `paymentDate` timeline field. |
| `backend/routes/export_routes.py` | SIP export uses the same month sequence and adds scheduled/expected/paid/actual/pending/skipped/failed/units columns. |
| `backend/test_sip_simplification.py` | Extended from 37 to **74 checks**, including all nine required database-backed calculation cases plus invalid/future as-of validation. |
| `backend/test_part3_features.py` | Legacy weekly-SIP assertions now respect the as-of rule: a future-dated instalment is excluded from today's totals while remaining in immutable history. |
| `src/context/AppContext.jsx` | Aggregates scheduled/expected/actual/pending/units summary fields; timeline wrapper forwards `asOfDate`. |
| `src/pages/Dashboard.jsx` | Per-SIP calculation table, explicit metric grid, incomplete-valuation wording and single-minus signed formatting. |
| `src/pages/MutualFunds.jsx` | Actual payment-date input, valuation as-of selector, expected/actual/pending summary, units/value display and timeline payment-date column. |
| `src/index.css` | Small date-input styling inside the SIP info strip. |
| `docs/03_final_report.md` | This section and the section 10 cross-reference. |

### 11.5 Final verification results

- `python -m compileall -q backend` — passed after the final backend edit.
- Full backend rerun: **12/12 test scripts passed, 0 failures** — `test_admin_rbac.py` 37; `test_api.py` 71; `test_catalogue_sip_features.py` all assertions; `test_forgot_password.py` 62; `test_historical_trades.py` 38; `test_part1_otp.py` 33; `test_part2_valuation.py` 65; `test_part3_features.py` 93; `test_registration_email.py` 35; `test_safe_deletion.py` 74; `test_settings.py` 52; `test_sip_simplification.py` **74**. That is **634 explicit PASS checks** plus the catalogue/SIP assertion suite.
- An intermediate full run exposed two stale `test_part3_features.py` assertions that expected a future-dated weekly instalment to count as of today. They were corrected to the as-of rule and the full suite was rerun clean; no production calculation was changed to satisfy the old expectation.
- `npm run lint` — completed with warnings only and no errors. `npm run build` — passed: `dist/assets/index-CSmoa5zU.js` **917.04 kB** (244.98 kB gzip), `dist/assets/index-BnFJ0qfn.css` **41.57 kB** (8.60 kB gzip), with the existing non-blocking chunk-size advisory only.
- `python migrate_all.py` — all additive migrations idempotent; `python verify_deployment.py` — passed. Final counts: `investors 11`, `administrators 1`, `stocks 16938`, `transactions 18`, `holdings 8`, `dividends 3`, `sips 2`, `goals 1`, `price entries 3`. The second SIP (`199`, browser test user `test3@example.com`) and its one BUY/holding were already present in the pre-change backup and were preserved, as required. SIP `139` is unchanged.
- Health recheck: `http://127.0.0.1:5000/api/health` returned `200 {"status":"ok"}`; `http://127.0.0.1:5173/` returned `200`.

### 11.6 Remaining configuration and limitations

- InvestIQ is still **not publicly deployed**; no hosting account, server, production database, domain, DNS or TLS certificate was provisioned in this workspace.
- AMFI availability and latency remain external. No offline or fabricated NAV is substituted. Verified local settings remain `AMFI_HISTORY_URL=https://www.amfiindia.com/api/nav-history`, `AMFI_REQUEST_TIMEOUT_SECONDS=20`, `AMFI_MAX_LOOKBACK_DAYS=10`. Live history lookups historically took roughly 6.5–7.5 seconds per date; an unavailable/retrying lookup could take about 70 seconds.
- Exact AMFI `SD_ID` matching and exact normalized scheme/plan/option names remain the only automatic match rules. Manual NAV is not part of the beginner flow.
- No Resend/SMTP provider is configured; forgot-password returns an explicit `503` with `delivered: false`, and registration OTP verification remains paused (`/verify-otp` and `/resend-otp` return `410`).
- Weak seeded local demo accounts, including `test3@example.com`, must be rotated or removed before public exposure. No secret, token, password hash, provider key or private backup was exposed in frontend code, logs or API responses.
- The built JS bundle still exceeds Vite's 500 kB advisory threshold; this is a non-blocking performance warning.

---

## 12. SIP expected-investment calculator and live browser verification (final 2026-11-28 round)

This section supersedes the earlier completion notes in sections 10 and 11 for the **current calculator round**. It records the real root cause found in the browser, the in-place fixes, the mandatory browser tests A/B/C, and the final verification. No duplicate SIP feature, mirrored SIP table or persisted duplicate schedule was created.

### 12.1 Real root cause found in the browser

- The browser was still hitting a **stale Flask process** that had been started before the current `scheduledInstallments` / `expectedInvestment` fields existed. The UI therefore showed no expected-investment figures even though the current source files contained them. Stopping stale PID `23176` and restarting the backend immediately made `/api/sips` return `scheduledInstallments: 9` and `expectedInvestment: 9000` for the existing ₹1,000 SIPs as of 2026-11-28.
- `SipModal` had only the saved-plan response and no pure client-side preview, so a beginner could not see `Monthly amount × Number of installments` while filling the form.
- Manual NAV entry still existed in adjacent/legacy paths (`FundInvestModal`, legacy `/instalment`, advanced `MARK_PAID`, correction compatibility and old documentation). Those are now explicitly separated from the beginner SIP flow; they are not used as a fallback for a normal SIP confirmation.

### 12.2 Backup and migration safety

- A fresh private pre-change SQL backup was taken before this round: `C:\Users\HP Laptop\AppData\Local\Temp\opencode\backups\investiq_before_sip_calculator_fix_20261128_230959.sql` (**6,407,934 bytes**). It was verified and was not published or committed.
- **No schema change was made in this round.** No table was dropped, recreated or truncated. Existing users, SIP plans (including `139`, `199` and `268`), transactions, NAV cache/status rows, audit history and all six immutable triggers were preserved.
- The only deleted rows after verification were the three temporary browser-created test SIPs `277`, `278` and `279`, their generated states and their test BUY transactions; a private JSON snapshot was saved outside the project first, and all six triggers were restored verbatim. Official AMFI NAV cache/status rows were deliberately left in place.

### 12.3 Exact changes

| File | Change |
| --- | --- |
| `backend/sip_calculation.py` | Added installment-day-aware `installment_date()`, separate `planned_month_sequence()`, and planned metrics (`plannedInstallments`, `plannedInvestment`, aliases). `expectedInvestment` remains amount × elapsed scheduled months; `plannedInvestment` is amount × the full selected term. |
| `backend/routes/sip_routes.py` | Uses the single calculation module for timeline/summary, exposes planned vs till-date fields and note, rejects future actions, and makes legacy `/api/sips/<id>/instalment` resolve official AMFI NAV automatically when no explicit NAV is supplied. Explicit `nav` remains advanced compatibility only. |
| `src/utils/sipCalculation.js` | New pure frontend mirror of the backend schedule/calculation for an instant live preview while the SIP form is being completed. The backend remains authoritative. |
| `src/pages/MutualFunds.jsx` | `SipModal` now shows the automatic calculation preview (monthly amount, planned installments, planned investment, scheduled till today, expected till today and the multiplication sentence). Saving shows an immediate SIP summary with the same figures and a clear `NAV unavailable` / automatic-NAV explanation. The one-time mutual-fund purchase modal and button are explicitly labelled as manual portfolio entry, not SIP. |
| `src/context/AppContext.jsx` | `addSIP` returns `{ sip }` so the saved creation summary can render saved values; legacy instalment notifications no longer tell beginners to enter NAV manually. |
| `backend/test_sip_simplification.py` | Extended with planned-term checks for A/B and open-ended through-today behavior. |

### 12.4 Mandatory browser tests (real UI text, not only API responses)

All tests ran in the in-app Chromium at `http://127.0.0.1:5173/#/sips` as `test3@example.com`, with the restarted backend on `127.0.0.1:5000`. The final browser console had **0 error entries**.

| Test | Setup | Visible result |
| --- | --- | --- |
| **A** | New SIP, ₹100/month, March 2026 – 28 Feb 2027 (scheme `131051`) | Live preview showed `Planned installments 12`, `Expected SIP investment ₹1,200`, `Scheduled till today 9`, `Expected till today ₹900`, and `Expected SIP investment = ₹100 × 12 planned installments = ₹1,200`. Immediate saved summary showed SIP `#277` with the same figures and the automatic-NAV explanation. |
| **B** | New SIP, ₹100/month, March 2026 – 31 Mar 2027 (inclusive end month) | Live preview and immediate saved summary for SIP `#278` showed `Planned installments 13`, `Expected SIP investment ₹1,300`, `Scheduled till today 9`, `Expected till today ₹900`, and `Expected SIP investment = ₹100 × 13 planned installments = ₹1,300`. |
| **C** | New SIP, ₹1,000/month, Jan 2026 – Nov 2026; Jan–Aug confirmed as **PAID** through the browser using official AMFI NAV (no manual NAV entry), Sep–Nov explicitly `PENDING` | Timeline summary showed `Scheduled 11`, `Expected investment ₹11,000`, `Paid 8`, `Actual invested ₹8,000`, `Pending amount ₹3,000`, `Skipped 0`, `Failed 0`. The September/October/November rows showed `Pending NAV` and `PENDING` with no units or current value. Latest valuation showed official AMFI NAV `₹26.03` dated `2026-11-25`, source `AMFI`. |

The Jan–Aug confirmations each returned HTTP `201` with `status: PAID` and real official NAVs; non-business days used the last actually published NAV with its real date (for example, Aug 2026 used the AMFI NAV published on `2026-07-31`). Sep–Nov were set to `PENDING` through the compatibility action because the beginner UI intentionally never asks for a NAV. No manual NAV or simulated value was entered, and no future month was counted as paid.

### 12.5 Automated and static verification

- `python -m py_compile` — passed for `backend/sip_calculation.py`, `backend/routes/sip_routes.py`, `backend/test_sip_simplification.py` and `backend/test_part3_features.py`.
- Full backend rerun: **12/12 test scripts passed, 0 failures** — `test_admin_rbac.py` 37; `test_api.py` 71; `test_catalogue_sip_features.py` all assertions; `test_forgot_password.py` 62; `test_historical_trades.py` 38; `test_part1_otp.py` 33; `test_part2_valuation.py` 65; `test_part3_features.py` **93**; `test_registration_email.py` 35; `test_safe_deletion.py` 74; `test_settings.py` 52; `test_sip_simplification.py` **80**. That is **640 explicit PASS checks** plus the catalogue/SIP assertion suite. `ALL BACKEND TESTS PASSED` was the final line.
- An intermediate full run exposed two stale `test_part3_features.py` assertions that expected a future-dated weekly instalment to be written into immutable history. They were corrected to the new boundary rule (future instalments are rejected) and the complete suite was rerun clean; no production calculation was relaxed to satisfy the old expectation.
- `npm run lint` — completed with warnings only and no errors (existing React `set-state-in-effect` / Fast Refresh advisories). `npm run build` — passed: `dist/assets/index-DIzc4iFN.js` **922.93 kB** (246.45 kB gzip), `dist/assets/index-BnFJ0qfn.css` **41.57 kB** (8.60 kB gzip), with the existing non-blocking chunk-size advisory only.
- `python verify_deployment.py` — `OK: required schema, ledgers, triggers and administrator are present` after all cleanup. Final health rechecks: `http://127.0.0.1:5000/api/health` and `http://127.0.0.1:5173/api/health` both returned `200 {"status":"ok"}`.

### 12.6 Cleanup and final integrity

- `cleanup_test_rows.py` was run before the suite and again after it. The final standard cleanup removed only temporary TST/OTP fixtures: 4 SIP timeline rows, 4 SIPs, 20 transactions, 9 holdings, 10 manual price history rows, 7 manual price rows, 15 TST stocks, 1 dividend, 9 portfolios and 1 OTP test investor, plus their test-only audit rows. It restored all six immutable triggers and returned the baseline to `stocks 16938`, `investors 11`, `transactions 26`, `holdings 9`, `dividends 3`, `sips 6`, `goals 1`, `price entries 3`; the `sips 6` count still included the three browser test plans below.
- Targeted browser-test cleanup then removed **only** SIPs `277`, `278` and `279`. Before deletion it verified preserved SIPs `139`, `199` and `268` still existed and wrote a private JSON snapshot of every touched row to `C:\Users\HP Laptop\AppData\Local\Temp\opencode\sip_calculation_browser_rows_removed_20261128.json` (**11,103 bytes**): 3 SIPs, 11 instalment-state rows and 8 generated BUY transactions.
- Deletion was committed with the six immutable triggers temporarily removed, derived holdings were rebuilt, and every trigger DDL was restored verbatim. The first helper attempt failed while reading `SHOW CREATE TRIGGER` with a dictionary cursor before dropping any trigger; `verify_deployment.py` confirmed all six triggers were still installed. After the trigger-read fix, the deletion and restoration completed; a final dictionary-row reporting line also failed after restoration, so the restored state was confirmed directly from the database instead.
- Direct final verification: SIP IDs are exactly **`139`, `199`, `268`**; `sip_instalment_state` is `0`; all six triggers are present; `nav_lookup_cache` is `11` and `nav_update_status` is `1`. Those official AMFI rows were deliberately preserved. `verify_deployment.py` reported final counts `investors 11`, `administrators 1`, `stocks 16938`, `transactions 18`, `holdings 8`, `dividends 3`, `sips 3`, `goals 1`, `price entries 3`. Holdings are 8 because derived holdings were rebuilt after the browser-test BUYs were removed; no preserved SIP, pre-existing transaction, NAV record or audit history was changed.

### 12.7 Remaining limitations

- Official AMFI/AMC NAV remains the only beginner SIP NAV source. If AMFI is unreachable or has no applicable published NAV, the month stays `PENDING`, shows `NAV unavailable` / `Pending NAV`, and keeps investment totals while leaving NAV-dependent units, value and returns incomplete. No offline or invented fallback exists.
- Live AMFI history lookups take roughly 6.5–7.5 seconds per date locally; an unavailable/retrying lookup can take about 70 seconds with the current 10-day lookback. This is an external latency limitation, not a fabricated result.
- Manual NAV is retained only as advanced compatibility (`MARK_PAID`, correction payloads, legacy `/instalment`) and in the explicitly isolated one-time fund purchase flow. It is never used to rescue a normal SIP confirmation.
- InvestIQ is still **not publicly deployed**; no hosting account, server, production database, domain, DNS record or TLS certificate was provisioned here.
- No Resend/SMTP provider is configured; forgot-password returns an explicit `503` with `delivered: false`, and registration OTP verification remains paused (`410` on verify/resend).
- Weak seeded demo accounts, including `test3@example.com`, must be rotated or removed before public exposure. JWTs remain in browser `localStorage`, so strict CSP/XSS hygiene and rate limiting are required before broad exposure.
- The built JS bundle still exceeds Vite's 500 kB advisory threshold; this is a non-blocking performance warning, not a functional failure.

