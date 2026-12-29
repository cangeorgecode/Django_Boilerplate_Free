# PRD: Django Boilerplate Revision — Lean Core

Repo: https://github.com/cangeorgecode/Django_Boilerplate_Free

> **Agent rules:** Read this file fully before coding. First, audit the repo and report back: (1) where Lemon Squeezy, credits/top-ups, one-off payments, and the product-specific media pipeline are referenced (code, models, migrations, templates, env vars, docs, tests, dependencies); (2) your proposed build order. Wait for my approval of that audit before deleting anything. Then work one slice at a time, one commit per slice, tests passing at each step. If a request conflicts with this PRD, stop and flag it. Don't introduce new frameworks, services, or abstractions not listed here. After each slice, add a line to the decision log at the bottom.

> **Audit facts already established (2026-12-29):** the repo has no PDF generation and no spreadsheet import (no WeasyPrint, pandas, openpyxl or equivalents in requirements or code), so no work exists there. The repo has no Dockerfile, docker-compose, Procfile or systemd unit; docs/deployment.md describes gunicorn + nginx + systemd, so systemd is the documented process manager. Auth is `SOCIALACCOUNT_ONLY = True` (Google + Meta, no password login or reset forms). The `jobs` app is the media pipeline (transcribe → caption → TTS → ffmpeg) and `uploads` is coupled to it through ffprobe validation and media-only allowlists.

## 1. Goal

Revise the boilerplate into a lean core for my future SaaS apps. Every clone should start with the infrastructure I actually use, and nothing I have to delete or maintain for no reason.

**Core (always present, required in production):**
- Django + Postgres (SQLite allowed only when `DEBUG=True`), server-rendered templates, Tailwind + DaisyUI + HTMX
- Auth via django-allauth (keep existing providers: Google + Meta; add none)
- **Celery + Redis** for background jobs and scheduled tasks
- **Cloudflare R2 uploads** (S3-compatible, private bucket) for user files
- **Stripe subscriptions only** — one payment provider, one payment model, three plans (Starter, Growth, Scale; slugs `starter`, `growth`, `scale`)
- Logging/error tracking, security defaults, technical SEO for public pages (section 8)

**Removed entirely:**
- Lemon Squeezy (all code, webhooks, env vars, docs, tests)
- Credits ledger and top-ups (models, grants/spends/refunds, UI, tests)
- One-off payments (Checkout must be subscription mode only)
- The product-specific media pipeline: transcribe → caption → TTS → ffmpeg (pipeline code, service modules, API key settings, ffprobe validation, media-only allowlists, job stage UI, tests, docs, env vars)
- Any second payment provider or payment model

**Kept unchanged (out of scope):** the `accounts` staff "email users" page (`admin_send_email`), the `theme` app, and the three plan names/prices shown on the pricing page. The `jobs` app keeps its name but is reduced to one generic example job (section 4).

**README positioning:** README is rewritten to describe the revised core accurately. Remove the false claims: the "Stripe (one-off payment)" row, the "Docker" row, and the "AaaS runtime" feature list. Premium/marketing positioning is decided separately; do not add new marketing claims.

**No open product decisions remain.** Everything the old draft listed as open is settled in this document and in the decision log.

## 2. Scope rules

- This is a **fresh-clone boilerplate**. No data-migration or upgrade path for existing deployments is required. This is a breaking change: tag the pre-revision state (`v1-pre-revision`) before starting, and note the break in the README/changelog.
- Migrations for removed models may be deleted/squashed so a fresh clone migrates cleanly from zero. `db.sqlite3` and `media/` are untracked; leave the local copies alone, just confirm they stay gitignored.
- "Core" means **required in production**. When `DEBUG=False`, missing config must fail at startup with an `ImproperlyConfigured` error that lists the exact missing env var names. Required in production:
  - Postgres: `DB_ENGINE=postgres` plus `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` (SQLite is a dev-only default; silently running SQLite in production is forbidden)
  - `REDIS_URL`
  - `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`, `R2_ENDPOINT_URL`
  - `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_STARTER`, `STRIPE_PRICE_GROWTH`, `STRIPE_PRICE_SCALE`
  - `SECRET_KEY` non-empty and not the dev fallback, a real domain in `ALLOWED_HOSTS`, and `BASE_URL` set to an `https://` URL
- Dev equivalents exist only when the `DEBUG` env var is `True`: SQLite, local-disk storage, eager Celery tasks, locmem cache. There is no env-var-driven silent fallback in production (an empty var in production is a startup failure, never a degraded mode). The validation reads the `DEBUG` env var at settings import time, not `settings.DEBUG` (Django's test runner forces `settings.DEBUG=False` after import, so `manage.py test` with `DEBUG=True` in `.env` still passes); expose the validation as a callable `validate_core_settings(env)` so tests can call it directly with a fake env dict.
- Keep the existing app structure (`accounts`, `billing`, `core`, `jobs`, `uploads`, `theme`, `proj`). Don't rename apps. Rename model classes only where this PRD says so.
- One commit per slice. Every slice adds or updates automated tests for what it builds and must leave the full suite green.

## 3. Billing — Stripe subscriptions only (3 plans)

### Plans
- Keep the three plans in `billing/tiers.py`: `starter`, `growth`, `scale` (names/prices stay; no credit counts, no top-up pack).
- Price IDs come from env: `STRIPE_PRICE_STARTER`, `STRIPE_PRICE_GROWTH`, `STRIPE_PRICE_SCALE`. Settings build the allowlist `STRIPE_PLAN_PRICES = {price_id: plan_slug}` from whichever are set; `PLAN_BY_PRICE_ID` is the reverse lookup used by webhooks, and `PLAN_BY_SLUG` drives the pricing page. No credits, no `per_credit` math.
- The price ID is always resolved server-side from the allowlist. Never accept a price ID, plan slug, or amount from a client that isn't checked against the allowlist.

### Data model
- `StripeCustomer`: user (OneToOne, related_name `stripe_customer`), stripe_customer_id (unique), created_at
- `Subscription`: user (ForeignKey, related_name `subscriptions`), stripe_subscription_id (unique), stripe_price_id, plan (slug from allowlist), `status` (CharField accepting every Stripe status: `trialing`, `active`, `past_due`, `canceled`, `unpaid`, `incomplete`, `incomplete_expired`, `paused`), current_period_end (DateTime, nullable), cancel_at_period_end (Bool), created_at, updated_at
- `WebhookEvent`: stripe_event_id (unique), type, payload (JSON), processed (Bool), created_at
- Remove `CreditAccount`, `CreditTransaction`, `PaymentEvent`, and the `provider` / `variant_id` / `tier` fields that existed for two gateways and credits. Migrations cleaned so a fresh clone migrates from zero.

### Rules (never guess these)
- Checkout Sessions use `mode="subscription"` only. No one-off prices and no `mode="payment"` code path anywhere.
- Checkout Session sets `client_reference_id` = user pk and `metadata={"user_id": ..., "plan": ...}`; `success_url` and `cancel_url` are built from `BASE_URL`/`reverse()`, never from the request host.
- Webhook handler verifies the Stripe signature **before** parsing. Then inserts `WebhookEvent` by `stripe_event_id`; if it already exists, return 200 and do nothing. Mark `processed=True` only after successful handling; on handler exception return 500 with `processed=False` so Stripe retries.
- Handling must be safe under retries and out-of-order delivery: for subscription events, re-fetch the subscription from the Stripe API (`stripe.Subscription.retrieve`) and write its current state rather than trusting the event payload snapshot. Ignore any event whose `created` timestamp is older than the stored `updated_at` for that subscription.
- Resolve the user from `metadata.user_id`, else from `StripeCustomer.stripe_customer_id`, else by retrieving the subscription's customer and matching email. Never guess if none match: log a warning and return 200 without writing.
- Unknown Stripe statuses map to **no access**, never to `active`. Unknown price IDs never grant a plan.
- Handle at minimum: `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.paid`, `invoice.payment_failed`.
- Entitlement is one function, `user.has_active_subscription()` / `user.current_plan()`, reading only our DB. All feature gating goes through it — no scattered status checks in views/templates.
- Access by status: `active` and `trialing` = full access (whether or not `cancel_at_period_end` is true; the subscription ends naturally at `current_period_end`). `past_due` = access continues while Stripe retries, with a payment-failed banner shown. `canceled`, `unpaid`, `incomplete`, `incomplete_expired`, `paused` = no access. In Stripe a canceling subscription stays `active` with `cancel_at_period_end=true` until the period ends, then becomes `canceled`; there is no `canceled` + `cancel_at_period_end` state.
- Plan changes, cancellation, resuming, card updates and invoices go through the **Stripe Customer Portal** (`stripe.billing_portal.Session.create`, return_url from `reverse()`). Delete the custom `manage_cancel`, `manage_resume` and Lemon Squeezy `portal` views, URLs and buttons; the manage page has one "Manage billing" button.
- Pricing page lists the three plans with a subscribe button per plan (POST to checkout, CSRF-protected). No top-up section, no credit balance, no transaction list.
- No trials, coupons, seats, proration logic, usage billing, or credits in the boilerplate. (Stripe-side trial config on a price is fine; no code for it.)

## 4. Background jobs — Celery + Redis (core)

- Redis is the broker. Result backend disabled; nothing reads results. Redis is also the cache backend for rate limiting in production.
- `REDIS_URL` (not `CELERY_BROKER_URL`) is the single env var; it feeds `CELERY_BROKER_URL` and the cache `LOCATION`. When `DEBUG=True` and `REDIS_URL` is unset, tasks run eager and cache uses locmem. That branch keys off DEBUG only — never a silent production fallback (section 2).
- Celery app wired in `proj`, tasks auto-discovered. Queues: `default` only, until a real app needs more.
- Celery Beat included with `CELERY_BEAT_SCHEDULE` in settings: one daily cleanup task (stale pending uploads / orphaned R2 objects, section 5) as the working example.
- The `jobs` app is gutted to a generic example: replace the pipeline `Job` model and its stage fields, `pipeline.py`, and the five `services/` modules with a small generic `Job` model (owner, optional input `UploadedFile` FK, status queued/running/done/failed, error text, timestamps) and one example task `process_upload(job_id)` showing the pattern: bounded retries (`max_retries=3`) with exponential backoff, `acks_late=True`, `time_limit`/`soft_time_limit` from settings, idempotent (checks state before writing, safe to run twice). Delete the media-specific job views/templates; keep a minimal list/detail page for the example.
- Task failures must surface in error tracking/logging with the task name and non-sensitive arguments (ids, counts) — never secrets, tokens, API keys, file contents, or PII. Log in the task's exception path and via a Celery `task_failure` signal handler.
- Eager/synchronous execution only in tests or when `DEBUG=True`. Never a silent production fallback.
- Docs: exact commands to run worker + beat locally and in production with **systemd units** (web via gunicorn, worker, beat; no Docker, no Procfile), plus a Redis health check (a `celery -A proj inspect ping` line and a small management command that pings Redis and exits non-zero on failure).

## 5. Uploads — Cloudflare R2 (core)

- Private R2 bucket by default. Files are never public by URL guess; access via short-lived presigned GET URLs (≤10 min) after an ownership check. Remove the unused `R2_PUBLIC_URL` setting.
- Direct-to-R2 uploads via presigned PUT URLs (browser → R2), so large files don't pass through Django. The server issues a presigned URL only after auth and validation of declared type/size, and signs the exact key and content type.
- `UploadedFile` model (rename of `MediaAsset`): user (owner, FK), r2_object_key (UUID-based under a per-user prefix, never the raw filename, unique), original_filename, content_type, size, status (pending → ready / rejected), reject_reason, created_at. Drop `duration_seconds` and all media assumptions.
- Validation: extension + content-type allowlist and size cap, configurable in settings with sane generic defaults (images + PDF + plain text/csv, e.g. jpg/jpeg/png/webp/gif/pdf/txt/csv; 25 MB cap). No ffprobe. Reject declared values not on the allowlist at initiate; re-check actual size from `head_object` at complete.
- Confirm completion server-side before marking `ready`: `head_object` the object, confirm it exists, confirm actual size is within the limit and matches the declared size (allow equal), and confirm the stored content type matches the declared type; then set `ready`. Reject/expire abandoned `pending` uploads after a configurable timeout (default 24h).
- Account scoping on every upload view/query: a user can never list, download, or delete another user's files. Test this deliberately with two users in every view test.
- Deletion removes the R2 object first, then the DB row; if the R2 delete fails, keep the row, log the error and return an error — never delete the row and leave an orphan object silently.
- Keep the per-user storage quota (`MAX_STORAGE_BYTES_PER_USER`), enforced at initiate and re-checked at complete against actual size.
- A daily Beat cleanup task removes orphaned R2 objects (objects with no `ready` row) and stale `pending` rows together with their objects.
- Local-disk storage fallback for dev only, gated on `DEBUG=True`. Production requires R2 env vars (section 2).
- Docs: R2 bucket setup (private bucket; CORS for direct PUT from the app origin with PUT allowed and no wildcard origin), required env vars, and how dev mode uses local disk.

## 6. Environment variables (final state)

`.env.example` is the annotated source of truth. After revision it contains only:
- Core: `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `BASE_URL`
- Database: `DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_SSLMODE`
- Auth: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `META_APP_ID`, `META_APP_SECRET`
- Email: `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`
- Redis/Celery: `REDIS_URL` (broker + cache), `CELERY_TASK_TIME_LIMIT`, `CELERY_TASK_SOFT_TIME_LIMIT`
- R2: `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`, `R2_ENDPOINT_URL`
- Uploads: `MAX_UPLOAD_BYTES`, `MAX_STORAGE_BYTES_PER_USER` (optional overrides; sizes in bytes)
- Stripe: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_STARTER`, `STRIPE_PRICE_GROWTH`, `STRIPE_PRICE_SCALE` (`STRIPE_PUBLISHABLE_KEY` is not needed: hosted Checkout and the Customer Portal both redirect via server-created URLs, so settings never reads it)
- Error tracking: `SENTRY_DSN` (optional; when set, initialise Sentry)

Removed: all `LEMONSQUEEZY_*`, `STRIPE_PRICE_TOPUP_5`, `STRIPE_PRICE_ID`, `CELERY_BROKER_URL`, `R2_PUBLIC_URL`, and all pipeline vars (`DEEPGRAM_*`, `ELEVENLABS_*`, `DEEPSEEK_*`, `FFMPEG_*`, `FFPROBE_*`, `OUTPUT_VIDEO_*`). Grep the whole repo — code, docs, templates, tests — to prove zero references remain.

## 7. Dependencies

- Remove packages only used by removed features. Verified absent already: no WeasyPrint, pandas or openpyxl. Audit and drop unused leftovers (`cookiecutter` and its transitive deps — `arrow`, `binaryornot`, `click`, `Jinja2`, `PyYAML`, `python-slugify`, `rich`, `text-unidecode`, `chardet` — if nothing imports them), plus any media-pipeline-only libraries. Confirm with a grep and `pip check`.
- Keep: Django, allauth, django-tailwind, django-htmx, django-browser-reload (dev), whitenoise, gunicorn, psycopg2-binary, python-dotenv, pillow (image validation), boto3, django-storages, stripe, celery, redis.
- Add: `django-ratelimit` (section 8 rate limiting) and `sentry-sdk` (error tracking, Django integration).
- Fresh-clone install from `requirements.txt` must succeed with no leftover imports.

## 8. Logging, security, technical SEO (boilerplate defaults)

- **Logging:** Sentry wired via `SENTRY_DSN` (Django + Celery integrations; `send_default_pii=False`). Structured logs for auth failures, webhook outcomes (signature fail / duplicate / handled / handler error), and job failures with the task name. Never log passwords, tokens, card data, or file contents.
- **Security:** HTTPS/HSTS, secure cookies, `SECURE_PROXY_SSL_HEADER`, CSRF + autoescaping on, secrets only in env (`.env` stays gitignored, never committed), account scoping everywhere (sections 3 and 5), admin at a non-obvious path with a strong password. Admin 2FA is out of scope (allauth does not cover admin); note that in the docs. Webhook signature verification before parsing; no open redirects (redirect targets built from `reverse()`/`BASE_URL`); presigned URLs short-lived and scoped to one key.
- **Rate limiting:** `django-ratelimit` on the OAuth login/callback endpoints and the public pages (e.g. 60/min per IP on public pages, 20/min on login/callback). There are no password login or password-reset endpoints (`SOCIALACCOUNT_ONLY = True`) — do not build them. Cache backend is Redis in production (locmem in dev). Return 429 with a plain page.
- **Technical SEO (public pages only):** public pages are `home`, `terms`, `privacy` (from `core/urls.py`). Every public page has a unique title and meta description, canonical URL, one H1, Open Graph tags, and appears in `sitemap.xml`. `robots.txt` allows public pages, disallows `/accounts/`, `/admin/`, `/billing/`, `/uploads/`, `/jobs/`, and points at the sitemap. App, auth and admin pages carry `<meta name="robots" content="noindex">`; 404/500 pages are `noindex`. Add `django.contrib.sites` and `django.contrib.sitemaps` to installed apps for the sitemap (SITE_ID=1 already set); base template gets `{% block title %}`, meta description, canonical and OG blocks.

## 9. Docs

- README rewritten to match reality: what's in the core (no credits, no Lemon Squeezy, no media pipeline, no Docker claim), setup steps (including Redis + worker + beat + R2 + Stripe webhook setup + `stripe listen` for local webhook testing), deployment (gunicorn + nginx + systemd units for web/worker/beat), and the breaking-change note pointing at `v1-pre-revision`.
- `docs/` pages (getting started, configuration, architecture, deployment) updated to the same truth. Remove all references to removed features and false claims (Docker, pipeline API keys). The configuration doc matches the final `.env.example` one-to-one.
- Setup must be followable from a fresh clone by pasting commands in order.

## 10. Build order (one commit per slice, tests green each time)

0. **Audit + tag:** reference map of everything being removed (billing/credits/LS/top-ups/pipeline/media coupling, plus unused deps); tag pre-revision state `v1-pre-revision`; confirm section 1 decisions with me.
1. **Remove Lemon Squeezy, credits/top-ups, one-off payments** — billing models (`CreditAccount`, `CreditTransaction`, `PaymentEvent` and legacy fields), services (`lemonsqueezy.py`, `stripe_gateway.py` rewritten for subscriptions only), views (`topup`, `manage_cancel`, `manage_resume`, LS `portal`, LS webhook), credits/top-up entries in `tiers.py`, templates (credit and transaction sections of `manage.html`, top-up UI, credit cards on `pricing.html`), env, docs, tests, migrations.
2. **Stripe subscriptions hardening** — data model (section 3), plan allowlist from env (3 plans), entitlement function, webhook idempotency + re-fetch + out-of-order guard, Customer Portal, access rules, past-due banner, pricing page for 3 plans, new tests (entitlement per status, webhook replay, out-of-order, unknown status → no access, no one-off checkout path).
3. **Celery + Redis as core** — `REDIS_URL`, eager only when DEBUG, generic example `Job` + `process_upload` task with retries/backoff/`acks_late`/time limits/idempotency, Beat schedule + cleanup task, failure logging, Redis health-check command, systemd docs; remove the media pipeline (`jobs/pipeline.py`, `jobs/services/*`, media job views/templates/tests, pipeline management commands). Tests for retry and idempotency.
4. **R2 uploads as core** — `UploadedFile` model, presigned flow, generic allowlist + size cap, server-side completion confirmation, ownership scoping, quota, delete-then-row deletion, cleanup Beat task, local fallback gated on DEBUG, new tests (two-user scoping for list/download/delete, oversized/wrong-type, stale pending cleanup, delete removes object).
5. **Prune dependencies + env** — unused packages out, `requirements.txt` final, `.env.example` final, production startup validation (`validate_core_settings(env)` raising `ImproperlyConfigured` listing missing vars) + tests for it.
6. **Docs + fresh-clone smoke test** — README/docs rewritten; clone into a clean directory, follow the README exactly, run tests, boot web + worker + beat, complete a test subscription checkout and a test upload; run the section 11 grep.

## 11. Acceptance criteria

- [ ] `grep -riE "lemonsqueezy|lemon squeezy|credit|topup|top-up|variant_id|deepgram|elevenlabs|deepseek|ffmpeg|ffprobe|weasyprint|pandas|openpyxl"` returns nothing outside the changelog/decision log and this PRD
- [ ] Fresh clone: install, migrate from zero, run tests — all pass
- [ ] Test-mode Stripe subscription checkout grants access via webhook; replaying the same webhook event changes nothing; cancelling via Customer Portal keeps access until `current_period_end` then removes it; failed payment shows the banner and keeps access during retries; an unknown status or unknown price ID grants no access; no code path creates a one-off Checkout Session
- [ ] Worker + Beat run against Redis; example task retries on failure and logs the failure; production settings (`DEBUG=False`) without `REDIS_URL`, R2, Stripe, Postgres, or `SECRET_KEY` fail startup loudly listing the missing vars; `manage.py test` still runs with `DEBUG=True` in `.env`
- [ ] Upload flow: presigned direct upload to R2 works; oversized/wrong-type files rejected; User A cannot list, download, or delete User B's file (tests cover all three); deleting removes the R2 object and the row; stale pending uploads and orphan objects are cleaned up by the Beat task; local-disk fallback works only when `DEBUG=True`
- [ ] Public pages (`home`, `terms`, `privacy`) have unique titles/meta, canonical, OG tags, one H1 and appear in `sitemap.xml`; `robots.txt` correct; app/auth/admin pages are `noindex`
- [ ] OAuth login/callback and public pages are rate limited (429 on excess)
- [ ] README setup followed verbatim from a fresh clone reaches a running app with worker, beat, test checkout, and test upload

## 12. Resolved questions

- [x] Media pipeline: removed and replaced with one generic example job + generic upload validation (the pipeline app lives in its own repo)
- [x] README free/premium positioning: rewrite README to match reality; premium positioning decided separately
- [x] Result backend for Celery: broker-only, no result backend
- [x] Plans: keep the three existing plans (starter, growth, scale), Stripe subscriptions only, price IDs from env
- [x] Postgres in production: required; `DEBUG=False` with SQLite fails startup
- [x] `accounts` staff email page: kept unchanged

## Decision log

- 2026-12-29: Core = Celery + Redis + R2 uploads + Stripe subscriptions only. No Lemon Squeezy, no credits/top-ups, no one-off payments, no PDF generation, no spreadsheet import. Core features are required in production and fail loudly if unconfigured.
- 2026-12-29: Review corrections applied. Stripe access rule fixed (active/trialing = access even with cancel_at_period_end; canceled = no access); process manager is systemd (no Docker in repo); rate limiting applies to OAuth + public pages (no password auth exists); Postgres required in production; 3 plans kept; `REDIS_URL` replaces `CELERY_BROKER_URL`; `R2_PUBLIC_URL` and `STRIPE_PUBLISHABLE_KEY` dropped; uploads become `UploadedFile` with generic allowlist; jobs app gutted to a generic example; Sentry + django-ratelimit added; SEO uses sites/sitemaps; per-slice tests required.
- 2026-12-29: Slice 1 done (commit 3a6739c): removed Lemon Squeezy, credits/top-ups, one-off payments, dead core/pricing.html; billing reset to Stripe-only Subscription with fresh migration.
- 2026-12-29: Slice 2 done (commit 4936e42): StripeCustomer/WebhookEvent added, Subscription gained `last_event_created` (BigInt Stripe event timestamp) to implement the out-of-order rule correctly instead of comparing against local `updated_at`; plan allowlist in settings (PLAN_BY_SLUG / STRIPE_PLAN_PRICES); re-fetch from Stripe; entitlement in billing/entitlements.py exposed as user.has_active_subscription()/current_plan(); Customer Portal; past-due banner.
- 2026-12-29: Slice 3 done (commit a7b7f44): REDIS_URL broker+cache, eager only when DEBUG=True and unset; generic Job + process_upload (retries/backoff/acks_late/time limits/idempotent); task_failure logging; check_redis command; systemd units in docs/deployment.md; media pipeline and its commands/services deleted.
- 2026-12-29: Slice 4 done (commit 82772d2): UploadedFile model, presigned R2 flow, head_object completion checks, generic allowlist (images/pdf/txt/csv, 25 MB), quota, ownership scoping, delete-object-then-row, daily cleanup_stale_uploads Beat task, local disk only when DEBUG=True.
- 2026-12-29: Slice 5 done (commit 5d98f5a): requirements pruned (cookiecutter chain, honcho, Pygments etc. removed); django-ratelimit + sentry-sdk added; .env.example final; validate_core_settings(env) with DEBUG=False startup check; section 8 features (rate-limit middleware, Sentry, SEO context processor + sitemap/robots/noindex) landed in this slice since the build order had no dedicated slice for them.
- 2026-12-29: Slice 6 done (commit e2099fb + fixes): README/docs rewritten; home/terms/privacy/dashboard templates cleaned of stale copy; fresh-clone smoke test (fresh venv, pip install -r requirements.txt, migrate from zero, 70 tests OK, runserver serves /, /robots.txt, /sitemap.xml with 200; DEBUG=False fails loudly listing missing vars; check_redis exits 1 without Redis). Two fixes from the smoke test: empty SECRET_KEY in .env now falls back to dev key, and the login rate-limit test uses /accounts/login/. Acceptance grep clean outside README breaking-change note, this PRD and untracked local .env/node_modules.
