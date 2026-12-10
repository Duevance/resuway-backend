# Career Development API — integrated backend

FastAPI modular monolith, Supabase Auth identity, SQLAlchemy/Alembic, and additive Part 2 commercial/operations modules. Part 1 routes and camelCase response contracts are retained.

## Runtime

- Python 3.12+
- PostgreSQL (Supabase recommended); SQLite is for local tests only
- Supabase Auth and private Storage
- Optional Redis + Celery
- Optional Razorpay, Resend and OpenAI-compatible AI provider

## Setup

```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill required Supabase/PostgreSQL values
```

Apply migrations explicitly; migrations are never run at app startup. **Important:** this archive has two independent Alembic heads with overlapping baseline schema. Inspect `alembic current`, `alembic heads` and `alembic history --verbose` and reconcile the actual deployed database revision before applying any migration. Do not run `alembic upgrade head` or `alembic upgrade heads` against production until the migration fork is resolved on a restored staging database.

Start the API after the database migration state is confirmed:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

API docs: `/docs`; liveness: `/live`; readiness (database): `/ready`; compatibility health: `/health`.

## Redis and Celery (optional)

Start Redis using your operating system's Redis service/package (no Docker required). Then:

```bash
# terminal 1 — API
uvicorn app.main:app --host 0.0.0.0 --port 8000
# terminal 2 — worker
celery -A app.tasks.celery_app.celery_app worker --loglevel=INFO
# terminal 3 — scheduler
celery -A app.tasks.celery_app.celery_app beat --loglevel=INFO
```

Set `REDIS_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND`. Worker entrypoints are intentionally isolated; add domain-specific handlers before routing production workloads to them.

## New API surface

All routes use `/api/v1`.

### Billing
- `GET /billing/plans`
- `POST /billing/orders` — server-side Razorpay order creation; requires `planPriceId` and `idempotencyKey`
- `POST /billing/verify` — verifies checkout HMAC and fetches payment from Razorpay before marking paid
- `GET /billing/history`
- `POST /billing/payments/{payment_id}/refund` — supports amountMinor for partial refunds and idempotencyKey
- `POST /billing/subscriptions` — Razorpay plan must already be provisioned and its ID stored in `plan_prices.provider_price_id`
- `POST /billing/subscriptions/{subscription_id}/cancel`
- `POST /billing/subscriptions/{subscription_id}/pause`
- `POST /billing/subscriptions/{subscription_id}/resume`
- `POST /billing/subscriptions/{subscription_id}/change-plan`
- `POST /billing/webhooks/razorpay` — raw-body HMAC validation and provider event deduplication

### AI
- `POST /ai/{feature}` where feature is one of resume-improvement, resume-tailoring, cover-letter, job-analysis, job-matching, truthguard, interview-questions, interview-evaluation, career-roadmap, linkedin-improvement, portfolio-improvement. AI is optional; missing credentials return 503. Resume improvement/tailoring responses include Truth Guard findings and must be reviewed before applying.
- `POST /ats/general` and `POST /ats/job-match` use deterministic Resuway analysis and persist reports. Scores are explainable heuristic signals, not vendor rankings or hiring predictions.

### Administration
- `GET /admin/users`
- `PATCH /admin/users/{user_id}/status`
- `GET /admin/payments`
- `GET /admin/subscriptions`
- `GET /admin/webhooks`
- `GET /admin/ai-usage`
- `GET /admin/tasks`
- `POST /admin/plans`

Admin role comes only from the database user record populated after verified Supabase JWT validation. Admin writes are recorded in `admin_audit_events`.

## Billing data and commercial configuration

Plan prices are stored in minor currency units (e.g. cents/paise) and are not hardcoded. Create plans/prices through the admin API or controlled database provisioning. `plans.metadata_json.features` maps feature keys to entitlement quantities. One-time paid checkout creates entitlements from that configured map. Monthly/annual Razorpay subscription creation requires an already configured provider plan ID. Merchant account approval and international recurring support are external prerequisites.

Financial records are append-oriented. Ledger rows are unique by idempotency key; do not update/delete ledger entries manually. Reconciliation must compare provider state before applying state transitions. Never trust frontend checkout completion alone.

## AI

`AI_PROVIDER`, `AI_API_KEY`, `AI_BASE_URL`, and `AI_MODEL` configure an OpenAI-compatible chat-completions adapter. It uses JSON-mode output and a Career Memory grounding prompt. User career records are user-provided evidence, not independently verified facts. AI token counts are stored; estimated provider cost is currently zero until a pricing schedule is configured.

## Resend

`RESEND_API_KEY` and `RESEND_FROM_EMAIL` configure the Resend service adapter. Supabase Auth continues to own authentication email workflows. Configure transactional templates and queue dispatch as part of deployment.

## Security and Supabase configuration

- Supabase is the only identity provider; JWTs are verified with project JWKS or the configured HS256 secret.
- Keep service-role, Razorpay and Resend credentials server-side.
- Keep resume/document buckets private; only return short-lived signed URLs after owner checks.
- Apply Supabase RLS to every user-owned table and deny anonymous access to private tables. The API uses service credentials only server-side.
- Configure exact frontend origins; do not use wildcard CORS with credentials.
- Admin role assignment is a trusted database operation, never a client-supplied field.
- Back up PostgreSQL and test point-in-time recovery before launch.

## Migration and recovery

`alembic upgrade head` is the controlled schema command. The Part 2 revision is additive and uses metadata create-if-missing to preserve existing tables. Downgrade is intentionally a no-op to protect financial/audit history. Back up before applying; restore to a separate database and validate row counts before cutover.

## Verification status and limitations

The combined regression suite and added local tests are run in the build environment. SQLite migration is checked. PostgreSQL/Supabase, real Razorpay checkout/webhooks/refunds/subscriptions, Redis worker execution, Resend delivery, and live AI provider calls require external credentials/services and have not been verified here. Do not treat this archive as externally certified production deployment.

Part 2 contains integration foundations. Complete the checklist in `docs/RESUWAY_PRODUCTION_DEPLOYMENT_GUIDE.md`, especially RLS, webhook event-to-ledger reconciliation, recurring plan provisioning, real task handlers, email templates, and PostgreSQL concurrency verification.

## Integration notes

See `docs/RESUWAY_ENHANCECV_INTEGRATION_REPORT.md` for this batch scope and test results, and `docs/RESUWAY_PRODUCTION_DEPLOYMENT_GUIDE.md` for deployment steps. The supplied EnhanceCV archive had no repository-wide licence; no EnhanceCV source code was copied.
