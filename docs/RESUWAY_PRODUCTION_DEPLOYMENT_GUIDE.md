# Resuway Deployment Guide — Launch Gate Edition

> **Important:** The supplied code package is not yet certified for first-customer launch. Read `Resuway-Launch-Readiness-Report.md` first. In particular, do not run Alembic upgrades against production while the migration graph has two heads.

## A. Backend local setup (Windows PowerShell)

Run commands from the extracted backend directory containing `requirements.txt`:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with real credentials (never commit or share it). At minimum configure:

```dotenv
APP_ENV=development
DEBUG=false
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/postgres
SUPABASE_URL=https://PROJECT.supabase.co
SUPABASE_ANON_KEY=YOUR_ANON_KEY
SUPABASE_SERVICE_ROLE_KEY=SERVER_ONLY_SECRET
SUPABASE_JWKS_URL=https://PROJECT.supabase.co/auth/v1/.well-known/jwks.json
SUPABASE_JWT_ISSUER=https://PROJECT.supabase.co/auth/v1
SUPABASE_JWT_AUDIENCE=authenticated
SUPABASE_STORAGE_BUCKET=career-private
FRONTEND_ORIGINS=http://localhost:5173
```

Start the API:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Local endpoints:
- API docs: `http://127.0.0.1:8000/docs`
- Liveness: `http://127.0.0.1:8000/live`
- Readiness (database connectivity): `http://127.0.0.1:8000/ready`

## B. Frontend local setup (Windows PowerShell)

Use Node.js **22.22.2 or later within a supported LTS line**, matching `.nvmrc` and `package.json` engine requirement. Run in the extracted frontend directory containing `package.json`:

```powershell
npm ci
Copy-Item .env.example .env.local
```

Set `.env.local`:

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
VITE_API_MODE=live
```

Then:

```powershell
npm run typecheck
npm test
npm run build
npm run dev
```

The production build must pass before deployment. Vite variables are public browser configuration; never put service-role, AI-provider, or Razorpay secret keys in `VITE_*` variables.

## C. Production environment

Backend:
- `APP_ENV=production`
- `DEBUG=false`
- PostgreSQL `DATABASE_URL`
- `SUPABASE_URL`, `SUPABASE_ANON_KEY`, server-only `SUPABASE_SERVICE_ROLE_KEY`
- `SUPABASE_JWKS_URL` (preferred) or configured JWT secret; correct issuer/audience
- `FRONTEND_ORIGINS` with only exact HTTPS production origins
- `SUPABASE_STORAGE_BUCKET` and verified private bucket/RLS policies
- Razorpay `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`
- AI `AI_PROVIDER`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`
- Email `RESEND_API_KEY`, verified `RESEND_FROM_EMAIL`
- Redis `REDIS_URL` for shared rate limiting in multi-worker deployments
- Optional error tracking DSN and production log configuration

Frontend:
- `VITE_API_BASE_URL=https://YOUR_API_HOST/api/v1`
- `VITE_API_MODE=live`

Use your hosting provider's secret manager for backend secrets. Do not commit `.env` files.

## D. Database migration safety — mandatory blocker

The package currently reports two Alembic heads: `20261128_part2` and `20261205_resume_studio_reports`. Do **not** run `alembic upgrade head`, `alembic stamp`, a database reset, or any destructive migration on the existing Supabase project yet.

Before any migration:
1. Take a provider-managed backup and verify a restore path.
2. Query the live `alembic_version` table and inspect the live schema.
3. Compare live tables/columns/indexes with both migration branches and the actual application models.
4. Determine which root migration(s) have already been applied and whether their operations overlap.
5. Have a DBA review an additive merge/reconciliation migration; do not blindly merge two independent initial schema roots.
6. Apply to a restored staging copy first; compare row counts and critical user-owned data before/after.
7. Apply to production only after approval and a rollback/forward-fix plan.

This guide does not assume the database is empty and no production database was modified in preparing this package.

## E. Razorpay setup and verification

1. Configure Razorpay test keys in backend secrets.
2. Configure product plans/prices and recurring plan IDs in the database/provider dashboard as required.
3. Register the HTTPS webhook endpoint `/api/v1/billing/webhooks/razorpay` with the exact webhook secret.
4. Exercise checkout, captured/authorized payments, duplicate and out-of-order events, invalid signature, amount/currency mismatch, refunds, subscription pause/resume/cancel/change-plan.
5. Verify ledger and entitlement state against provider records.
6. Only after successful test-mode reconciliation switch to live keys and register the live webhook URL.

Never mark an order paid based only on a browser callback; server-side verification and webhook reconciliation are required.

## F. AI and email setup

Configure AI credentials only on the backend. Test missing key, timeout, rate limit, provider 5xx, malformed output, token/cost limits and unsupported claims. AI output must remain a draft until the user approves it.

For email, verify sender domain and SPF/DKIM/DMARC, production redirect URLs and confirmation/recovery flows. Test delivery to real inboxes and failure handling.

## G. Launch checklist

- [ ] Migration graph reconciled and tested against restored staging database.
- [ ] Existing user records and documents verified preserved.
- [ ] Frontend `npm ci`, typecheck, tests and production build all pass.
- [ ] Backend tests pass in clean environment.
- [ ] Cross-account authorization and private document access tests pass.
- [ ] Supabase Auth confirmation/recovery/logout tested.
- [ ] Private Storage policies and signed URL expiry verified.
- [ ] Razorpay test-mode payment/webhook/refund/subscription lifecycle reconciled.
- [ ] AI provider success and failure modes tested; budgets/limits enabled.
- [ ] Email sender/domain and transactional flows verified.
- [ ] Privacy Policy and Terms replaced with final counsel-approved documents; contact and retention details complete.
- [ ] Desktop/tablet/mobile QA complete.
- [ ] TLS, exact CORS, secrets, Redis, monitoring, alerts, backups and restore drill configured.
- [ ] Production smoke tests and incident/rollback owner assigned.

**Do not accept real customers or real payments until every mandatory item is checked.**
