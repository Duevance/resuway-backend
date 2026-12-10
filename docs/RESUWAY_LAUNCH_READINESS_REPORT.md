# Resuway Launch-Readiness Report

**Audit date:** 10 December 2026  
**Scope:** Supplied Resuway frontend/backend ZIPs and the previously prepared production ZIPs.  
**Decision: NOT READY FOR FIRST-CUSTOMER PRODUCTION LAUNCH.**

This report intentionally distinguishes local checks from live provider checks. No claim of live production readiness is made.

## 1. Verified and working in the supplied code package

- Backend Python compilation: passed (`python -m compileall -q app migrations tests`).
- Backend automated tests: **29 passed**, with 2 FastAPI deprecation warnings (`python -m pytest -q`).
- The backend application exposes health endpoints `/health`, `/live`, `/ready` and API documentation at `/docs`.
- Supabase JWT validation code supports JWKS or configured HS256 secret validation, with issuer/audience/expiry/subject checks.
- Billing code includes Razorpay checkout signature verification and webhook HMAC verification; tests exercise the signature helper functions.
- Frontend source includes a mock adapter explicitly restricted to non-production builds by `import.meta.env.PROD` check in `src/config/env.ts`.
- Delivery archives contain `.env.example` files but no `.env` credential files.
- Delivery archives were cleaned of Python bytecode/cache files; backend `.gitignore` and local run instructions were added.

## 2. Checks attempted and results

| Check | Result | Evidence / limitation |
|---|---|---|
| Backend compile | PASS | `python -m compileall -q app migrations tests` |
| Backend tests | PASS | `29 passed, 2 warnings` |
| Alembic graph | BLOCKED | `alembic heads` reports two independent heads: `20261128_part2` and `20261205_resume_studio_reports`. |
| Frontend dependency install | BLOCKED | `npm ci --ignore-scripts --no-audit --no-fund` exceeded the available execution window. |
| Frontend production build | NOT RUN SUCCESSFULLY | `npm run build` failed because install did not complete and `vite/client` types were unavailable. |
| Frontend tests | NOT RUN | `vitest` was unavailable because dependency installation did not complete. |
| Live Supabase/Auth/Storage | NOT VERIFIED | No live credentials or production environment were supplied for safe end-to-end checks. |
| Live Razorpay checkout/webhooks/refunds | NOT VERIFIED | No merchant test/live credentials or provider dashboard access supplied. |
| Live AI provider | NOT VERIFIED | No provider credentials/model endpoint supplied for a live call. |
| Email delivery | NOT VERIFIED | No transactional email provider credentials/domain verification supplied. |
| Responsive browser testing | NOT VERIFIED | No successful browser-based run against a built frontend in this audit. |
| Dependency vulnerability audit | NOT RUN | Network/dependency installation constraints; no `npm audit`/Python audit result claimed. |

## 3. Launch blockers

### Critical — database migration history

The backend migration graph has two independent heads:
- `20261128_part2` (parent `c32991eb78fe`)
- `20261205_resume_studio_reports` (parent `20261130_resuway_fresh`)

Do not run `alembic upgrade head`, `stamp`, reset, or destructive migration commands against Supabase. Before migration, take a verified backup, inspect the live `alembic_version` table and schema, determine which root migration represents the deployed schema, then create a reviewed additive reconciliation/merge migration if appropriate. This audit did not connect to or alter Supabase.

### Critical — legal documents are draft placeholders

The frontend privacy policy and terms text explicitly say they are draft templates requiring qualified legal review. The terms page has no complete final terms and privacy content does not establish final controller identity, jurisdiction, retention periods, processors/subprocessors, international transfers, data-subject request channel, breach contact, or final deletion/backup policy. Replace and approve these disclosures before collecting real customer data or accepting payment.

### High — frontend release verification

Node in this execution environment was `v22.16.0`, below the package engine requirement `>=22.22.2`. Dependency installation timed out. Therefore frontend typecheck/build/tests are unverified. Use Node `22.22.2` (or a later supported LTS satisfying the package engine), run `npm ci`, `npm run typecheck`, `npm test`, and `npm run build` in a clean environment, and fix all failures.

### High — live integrations not exercised

Supabase signup/login/refresh/logout, email confirmation, password recovery, user isolation, private Storage upload/download, Razorpay order/checkout/capture/refund/subscription/webhook event replay, AI provider success/timeout/rate-limit/malformed response, and email delivery have not been exercised against provider test environments. Code-level signature helpers passing is not equivalent to a complete payment verification.

### High — production operations

The rate limiter uses an in-process fallback when Redis is not configured; this is not a shared limit across multiple application workers/instances. Configure Redis for horizontally scaled production and test outage behavior. Configure backups, restore drills, monitoring/error tracking, TLS, domain/CORS, secret rotation, log redaction and incident contacts before launch.

## 4. Security and privacy review observations

- Supabase JWT verification checks token signature and required claims in code; live issuer/JWKS behavior is unverified.
- Razorpay checkout and webhook signature verification functions exist; complete provider event lifecycle and idempotency under concurrent delivery remain unverified.
- Supplied backend configuration includes production-required environment checks, but optional integrations remain optional until configured.
- Private document storage and access policies require verification in the actual Supabase project; a bucket name in configuration is not proof of private bucket policies.
- Ensure production CORS contains only the final HTTPS frontend origins.
- Set `APP_ENV=production`, `DEBUG=false`, a PostgreSQL `DATABASE_URL`, Supabase URL/anon key/JWKS or JWT secret, issuer/audience and server-only service role key. Never expose service-role, AI or Razorpay secret keys to Vite/browser variables.
- Run a current dependency/SCA scan after dependency installation; no clean vulnerability status is asserted here.

## 5. External configuration required

- Supabase project URL, anon key, server-only service role key, JWT JWKS URL/issuer/audience, PostgreSQL connection string, private Storage bucket and RLS/storage policies.
- Razorpay test credentials first, then live key ID/secret/webhook secret, configured plans/prices and HTTPS webhook URL.
- AI provider name, server-side API key, base URL and model; define usage budgets and provider-side limits.
- Transactional email provider key, verified sender/domain, SPF/DKIM/DMARC and production redirect URLs.
- Redis URL for shared rate limiting/background jobs if using multiple workers.
- Frontend public API base URL and exact production CORS origin.
- Final legal entity/contact/jurisdiction/retention/processor disclosures approved by counsel.

## 6. Required go-live gate

Do not accept real customers until all of these are complete:
1. Reconcile migration heads against a fresh Supabase backup and actual schema; apply only reviewed additive migrations and verify existing records remain.
2. Install frontend dependencies on supported Node; pass typecheck, test suite and production build.
3. Run end-to-end workflows using separate test accounts: signup/confirmation/login/logout/recovery; resume create/edit/import/export; ATS/job match; AI review/approve; cover letter; interview prep; application tracker; LinkedIn/roadmap; data export/deletion.
4. Prove cross-user access is denied for every private resume, report, file, application and profile endpoint.
5. Verify Storage bucket is private and signed URLs expire; test file limits and malicious/malformed files.
6. Test Razorpay in test mode including valid/invalid signatures, duplicate webhook event, out-of-order events, amount/currency mismatch, refunds and subscription lifecycle; reconcile ledger and entitlements.
7. Test AI missing credentials, timeout, 429, provider 5xx, invalid JSON, fabricated claims and budget enforcement.
8. Replace legal placeholders and verify consent links and contact channels.
9. Complete desktop/tablet/mobile browser QA, production deployment smoke tests, monitoring, backup and restore drill.

## 7. Final verdict

**NOT LAUNCH READY.** The backend test suite and Python compilation pass, but migration reconciliation, frontend build/test verification, legal approval and live external integration tests remain launch blockers. The supplied ZIPs are prepared code packages, not a certification that production deployment is safe. No production database was modified during this audit.
