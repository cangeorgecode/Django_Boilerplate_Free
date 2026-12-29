# Architecture

djbp_free is a Django monolith with a clear seam for background work. One code
path runs the web app; the same code runs a Celery worker (or inline, in dev).

## Apps

| App        | Responsibility                                                  |
|------------|-----------------------------------------------------------------|
| `proj`     | Settings, URLs, Celery app config, rate-limit middleware, production config check |
| `core`     | Base templates, home/dashboard/terms/privacy/robots views, sitemap, SEO context |
| `accounts` | Allauth overrides, profile, staff email page                    |
| `billing`  | Plans, Stripe checkouts, webhook handler, `StripeCustomer`/`Subscription`/`WebhookEvent`, entitlements |
| `uploads`  | `UploadedFile`: presigned R2 uploads, completion checks, quota, cleanup task |
| `jobs`     | One generic example `Job` + `process_upload` Celery task        |
| `theme`    | django-tailwind app; Tailwind v4 + daisyUI sources              |

## Auth flow

- `SOCIALACCOUNT_ONLY=True`: only social login exists. `/accounts/login/`
  renders the login template; signup/password-reset URLs are not registered.
- Provider credentials come only from env (`SOCIALACCOUNT_PROVIDERS` APP
  dicts) — no `SocialApp` rows in the DB, ever. A provider without creds is
  filtered out of `{% get_providers %}` and its button disappears.
- `SOCIALACCOUNT_LOGIN_ON_GET=True`: the provider login URL is a pure redirect
  to the provider's consent page.
- After the OAuth callback, allauth logs the user in and redirects to
  `LOGIN_REDIRECT_URL`.

## Billing

- `billing/tiers.py` is the single source of truth for the three plans; price
  IDs come from env as an allowlist built in settings (`PLAN_BY_SLUG`,
  `STRIPE_PLAN_PRICES`).
- Checkout resolves the price server-side from a plan slug and always uses
  `mode="subscription"`. Plan changes, cancellation and card updates go through
  the Stripe Customer Portal.
- Webhooks (`/billing/webhooks/stripe/`) verify the signature **before**
  parsing, deduplicate via the unique `WebhookEvent.stripe_event_id` (marking
  `processed` only on success so failures retry), re-fetch subscription state
  from Stripe, and ignore events older than the stored one. Unknown statuses or
  price IDs grant no access.
- Entitlement is one function pair on the user: `user.has_active_subscription()`
  and `user.current_plan()` (`billing/entitlements.py`), reading only our DB.

## Background jobs

- Celery talks to Redis (`REDIS_URL`, broker only, no result backend). Beat runs
  the daily upload cleanup task.
- `jobs.tasks.process_upload` is the example task: bounded retries with
  exponential backoff, `acks_late`, time limits from settings, idempotent (a
  DONE job is left alone).
- Failures are logged with task name and safe args via the `task_failure`
  signal handler in `proj/celery.py` and surface in Sentry when configured.
- Eager execution happens only when `DEBUG=True` and `REDIS_URL` is unset.

## Storage and uploads

- `STORAGES['default']` is `S3Storage` (R2) when all four R2 variables are set;
  in production R2 is required (startup check), in dev it falls back to local
  disk.
- All R2 transfers use presigned URLs scoped to the exact key, content type
  and a short TTL — the bucket is private.
- `UploadedFile` rows move pending -> ready/rejected. Completion is confirmed
  server-side (`head_object`: existence, size, content type). Every view
  filters by `user=request.user`.
- `STORAGES['staticfiles']` is `CompressedManifestStaticFilesStorage`
  (WhiteNoise serves static in production; run `collectstatic` on deploy).

## Security defaults

- Production config check (`proj/settings_checks.py`) raises
  `ImproperlyConfigured` listing missing Postgres, Redis, R2, Stripe and core
  variables when `DEBUG=False`.
- Production settings block: HSTS, secure cookies, SSL redirect,
  `X-Frame-Options: DENY`, nosniff, referrer policy.
- Rate limiting middleware (`proj/middleware.py`): OAuth login/callback
  (default 20/min per IP) and public pages (default 60/min), cache backed by
  Redis in production.
- Upload allowlists (extension + content type + size), UUID keys, ownership
  checks on every query, delete-object-before-row.
- Explicit field whitelists on forms; no `fields='__all__'`; user content is
  never rendered unescaped.
- SEO: public pages (home, terms, privacy) get unique titles/descriptions,
  canonical, OG tags, sitemap entry; app/auth/admin pages are `noindex`.

## Where to extend

- New plan: edit `billing/tiers.py`, add a matching price env var in settings.
- New background task: add a `@shared_task` in your app; Celery auto-discovers
  it. Schedule periodic tasks in `CELERY_BEAT_SCHEDULE`.
- New upload type: extend `UPLOAD_ALLOWED_EXTENSIONS` /
  `UPLOAD_ALLOWED_CONTENT_TYPES` in settings.
- New page: add a view in `core/` (or a new app), a URL, and a template
  extending `core/base.html`. Add it to `core/context_processors.PUBLIC_PAGES`
  if it should be public and indexed.
- New Tailwind classes: edit templates, then `npm run build` in
  `theme/static_src` (or keep `npm run dev` running).
