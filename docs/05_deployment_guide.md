# InvestIQ — Public Deployment Guide

**Status:** deployment-ready configuration and runbook. InvestIQ is **not publicly deployed** by this repository. Publishing still requires your hosting server, database, domain and DNS credentials.

Email OTP verification remains deliberately disabled (`EMAIL_VERIFICATION_REQUIRED=false`). Do **not** configure Resend, SMTP or DNS email records for verification as part of this deployment.

---

## 1. Architecture and trust boundaries

| Layer | Production technology | Public access |
| --- | --- | --- |
| Browser | Built static React/Vite site in `dist/` | HTTPS on your domain |
| Reverse proxy | Nginx (template: `deploy/nginx.conf.example`) | TLS termination, `/api` proxy, SPA fallback |
| API | Flask behind Gunicorn (`backend/wsgi.py`) | Bound to `127.0.0.1:5000`; not public directly |
| Database | MySQL 8, private network/local to API | Credentials only in backend `.env` |

The recommended layout uses one public origin (`https://www.example.com`) with Nginx forwarding `/api/` to the private API. This avoids browser CORS entirely. A separate API subdomain is supported, but then `CORS_ORIGINS` and `VITE_API_URL` must both list the exact origins.

---

## 2. Production environment variables

### Backend: `backend/.env`

Create it from `backend/.env.example`. Keep the real file private (`chmod 600`) and inject it as a secret on your hosting platform. Never commit it.

Required production values:

```dotenv
APP_ENV=production
FLASK_DEBUG=false
SECRET_KEY=<long-random-secret>
DB_HOST=<private-db-host>
DB_PORT=3306
DB_USER=<investiq-db-user>
DB_PASSWORD=<strong-db-password>
DB_NAME=stock_portfolio_management
JWT_EXPIRES_HOURS=24
CORS_ORIGINS=https://www.example.com
TRUSTED_PROXY_COUNT=1
FORCE_HTTPS=true
HSTS_MAX_AGE=31536000
MAX_CONTENT_LENGTH_MB=8
EMAIL_VERIFICATION_REQUIRED=false
```

- `APP_ENV=production` fails closed if `SECRET_KEY` is still the development placeholder.
- `FLASK_DEBUG=false` is mandatory. The Werkzeug debugger must never be exposed.
- `TRUSTED_PROXY_COUNT=1` is appropriate for one trusted reverse proxy only. Set `0` if Flask is directly reachable on a private network without a proxy.
- `CORS_ORIGINS` must be exact origins, comma-separated, with no `*`. Include both frontend origins only if you serve more than one domain.
- OTP routes remain registered but return an explicit `410` while verification is paused. Registration creates a verified customer and signs them in immediately.
- SMTP and Resend variables are intentionally absent. Do not add them for this deployment.

Generate a secret locally without displaying it in logs or chat:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Store that value only in the private backend environment.

### Frontend: root `.env.example` → `.env`

```dotenv
VITE_API_URL=/api
VITE_API_TARGET=http://127.0.0.1:5000
```

- `VITE_API_URL=/api` is correct for the same-origin Nginx layout.
- For a separate API domain use `VITE_API_URL=https://api.example.com/api`, then set backend `CORS_ORIGINS=https://www.example.com`.
- Vite embeds `VITE_*` values into `dist/` at **build time**. Rebuild after changing them.
- Frontend environment files must contain no passwords, tokens or database credentials.

---

## 3. Database preparation and safe migrations

InvestIQ expects the existing `stock_portfolio_management` schema. The legacy `database/01_schema.sql` targets a different older schema and includes `DROP TABLE`; **do not run it on production**.

1. Take a verified backup:

   ```bash
   mysqldump --routines --triggers --single-transaction \
     -u <user> -p stock_portfolio_management > backups/pre_deploy_$(date +%Y%m%d_%H%M%S).sql
   ```

2. Confirm the dump is non-empty and contains the six triggers.

3. From `backend/`, run the ordered additive migration runner:

   ```bash
   python migrate_all.py
   ```

   It runs: phase-16 upgrade, Part 1 OTP/manual prices, Part 3 catalogue metadata, safe deletion, settings/preferences, unique usernames, SIP timelines, and admin roles. Every script is ledger-guarded and never drops customers, transactions, holdings or audit history.

4. Verify schema, ledgers, triggers and the admin account:

   ```bash
   python verify_deployment.py
   ```

5. Create the single initial administrator exactly once:

   ```bash
   python setup_admin.py
   ```

   Use `ADMIN_EMAIL` / `ADMIN_PASSWORD` injected as secrets, or the hidden interactive prompt. The password is bcrypt-hashed, never printed and never exposed by an API. `setup_admin.py` refuses to create a second administrator.

### Admin recovery

If the sole admin is locked out or deactivated, use `backend/recover_admin.py` on the host with database access. It refuses unless exactly one admin exists and requires the literal confirmation `RESET`.

Validate first without changing data:

```bash
ADMIN_RECOVERY_DRY_RUN=true python recover_admin.py
```

Then rotate with secret injection or hidden prompts:

```bash
ADMIN_RECOVERY_CONFIRM=RESET python recover_admin.py
```

This reactivates that admin, replaces the bcrypt hash and increments `token_version` to revoke existing sessions. It does not create another admin and never displays the password. Avoid putting passwords in shell history; prefer platform secret injection or the interactive prompt.

---

## 4. Backend deployment

On a Linux host:

```bash
sudo apt update && sudo apt install python3-venv python3-pip mysql-client nginx -y
sudo mkdir -p /srv/investiq
sudo chown -R investiq:investiq /srv/investiq
cd /srv/investiq/backend
python3 -m venv venv
venv/bin/pip install -r requirements-prod.txt
chmod 600 .env
```

Install `deploy/investiq.service.example` as `/etc/systemd/system/investiq.service`, adjust paths and user, then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now investiq
sudo journalctl -u investiq -f
```

Gunicorn binds `127.0.0.1:5000`; the public proxy owns TLS. Do not expose port 5000 in the firewall.

Production behavior included in the code:

- JSON error responses for HTTP and unexpected errors; stack traces and SQL details are logged server-side only.
- `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy` headers.
- HSTS when HTTPS is detected or `FORCE_HTTPS=true`.
- Request size cap from `MAX_CONTENT_LENGTH_MB`.
- `/api/health` checks database connectivity and returns `503` when degraded.

---

## 5. Frontend deployment

On a build machine or the server:

```bash
cd /srv/investiq
npm ci
# Ensure root .env contains the correct VITE_API_URL before building.
npm run build
sudo rsync -a dist/ /var/www/investiq/dist/
```

Install `deploy/nginx.conf.example` as an Nginx site, replace `example.com`, certificate paths and filesystem paths, then reload:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

Nginx requirements:

- `try_files $uri $uri/ /index.html;` so hash routes and page refreshes work.
- `/api/` proxied to `http://127.0.0.1:5000` with `X-Forwarded-Proto` set.
- TLS 1.2+ and HSTS.
- Static asset caching, but no caching of `index.html`.

If you use a static host instead of Nginx, configure an equivalent SPA fallback and `/api` reverse proxy, or build with an absolute `VITE_API_URL` and matching backend CORS.

---

## 6. Domain and DNS

At your DNS provider, for `example.com` and `www.example.com`:

| Type | Name | Value | Purpose |
| --- | --- | --- | --- |
| A | `@` | server IPv4 | Apex domain |
| AAAA | `@` | server IPv6, if available | Apex IPv6 |
| A / CNAME | `www` | server IPv4 / `@` | WWW host |
| A / CNAME | `api` | server IPv4 / `@` | Only for a separate API subdomain |

Wait for propagation, then issue a certificate:

```bash
sudo certbot --nginx -d example.com -d www.example.com
sudo certbot renew --dry-run
```

No DNS records are needed for email because OTP verification is paused.

---

## 7. Exact steps to publish InvestIQ online

1. Provision a Linux server, MySQL 8 database and a private DB user with least privilege.
2. Point DNS A/AAAA/CNAME records at the server and wait for propagation.
3. Copy this repository to `/srv/investiq`; do not copy the private local `backend/.env` or SQL backups.
4. Create `backend/.env` from the template with production values; keep `EMAIL_VERIFICATION_REQUIRED=false`.
5. Restore a known-good database dump if starting on a fresh host, then run `python migrate_all.py` and `python verify_deployment.py` from `backend/`.
6. Run `python setup_admin.py` once with secret-injected admin credentials.
7. Install Python production dependencies and the systemd unit; start Gunicorn on `127.0.0.1:5000`.
8. Create root `.env` with `VITE_API_URL=/api`, run `npm ci && npm run build`, and publish `dist/` to `/var/www/investiq/dist`.
9. Install the Nginx template with the real domain and certificate paths; verify configuration and reload Nginx.
10. Issue the TLS certificate with Certbot and confirm renewal.
11. Check `https://www.example.com/api/health` returns `{"status":"ok"}`.
12. Test customer registration/login, admin login, role denial, dashboard and a small non-destructive feature smoke test.
13. Set up scheduled encrypted database backups, log rotation and monitoring. Only then announce the site.

---

## 8. Post-deployment verification

- `GET /api/health` → `{"status":"ok"}`; a degraded response means database connectivity failed.
- Customer sign-up lands directly on the customer dashboard; no OTP screen appears.
- Customer token receives `403` from `/api/admin/stats`; anonymous request receives `401`.
- Administrator reaches `#/admin`, sees DB-derived statistics, searches users and can deactivate/reactivate.
- HTTPS redirects HTTP, HSTS is present, and Flask `debug` is off.
- No `.env`, backup SQL, password hash or admin secret is reachable from the web root or Git history.
- Browser console and backend logs have no unhandled errors during the smoke test.

---

## 9. Rollback

1. Stop the app: `sudo systemctl stop investiq`.
2. Keep the failing logs and database dump for diagnosis.
3. Restore the last verified dump with `mysql -u <user> -p stock_portfolio_management < backups/<verified-dump>.sql`.
4. Redeploy the previous application revision and rerun `python verify_deployment.py`.
5. Start the app and repeat the post-deployment checks.

Migrations are additive and ledger-guarded, but restoring a dump is a full replacement operation. Never run the legacy `database/01_schema.sql` as a rollback.

---

## 10. Remaining deployer responsibilities and limitations

- No hosting credentials, domain or DNS were configured here; the site is **not** live.
- OTP verification remains disabled by design. Re-enabling it requires deliberate SMTP configuration and changing `EMAIL_VERIFICATION_REQUIRED=true`.
- JWTs are stored in browser `localStorage`. Use strict CSP/XSS hygiene; HttpOnly cookie migration is a separate hardening project.
- No global login rate limiter is included. Add a trusted proxy/WAF rate limit or Flask-Limiter before broad public exposure.
- Existing seeded demo accounts use weak documented passwords for local verification. Rotate or remove them before public exposure; do not delete real customer history.
- Scheduled backups, log shipping, uptime alerts and CI/CD are deployment-platform responsibilities.
- No licensed live market feed exists. Prices and NAVs are only manual or official imported reference values, never invented.
