# Configuration

Everything is configured through environment variables in `.env` (copy
`.env.example` to get the full annotated template).

In development (`DEBUG=True`) every optional service degrades to a local
equivalent: SQLite, local disk, eager tasks, locmem cache, console email. In
production (`DEBUG=False`) the core services are required and the app fails at
startup listing exactly which variables are missing.

Rules:

- `load_dotenv` runs with `override=False`: a variable exported in your shell
  beats the `.env` value.
- Values are read at settings import; restart the dev server after changing
  `.env`.

## Core

| Variable       | Default                        | Notes                                             |
|----------------|--------------------------------|---------------------------------------------------|
| `BASE_URL`     | `http://localhost:8000`        | Public base URL, used in redirect URIs and links; must be `https://` in production |
| `SECRET_KEY`   | insecure dev fallback          | **Required in production**: `python -c "import secrets; print(secrets.token_urlsafe(64))"` |
| `DEBUG`        | `False`                        | `True` for local dev                              |
| `ALLOWED_HOSTS`| localhost,127.0.0.1,...        | Comma-separated; include `testserver` for tests; production needs your real domain |

## Database

`DB_ENGINE=sqlite` (default) uses `db.sqlite3` — dev only. Production
requires Postgres:

```
DB_ENGINE=postgres
DB_NAME=...
DB_USER=...
DB_PASSWORD=...
DB_HOST=localhost
DB_PORT=5432
DB_SSLMODE=prefer        # use 'require' in production
```

## Auth — Google (primary) and Meta/Facebook

Social-only auth (`SOCIALACCOUNT_ONLY=True`): there is no local
username/password signup and no password-reset flow. Google supplies the
verified email.

**Google**

1. Google Cloud Console -> create a project -> APIs & Services -> Credentials
   -> Create credentials -> **OAuth client ID** -> Web application.
2. Add authorized redirect URI: `<BASE_URL>/accounts/google/login/callback/`
3. Copy the client ID and secret:

```
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
```

**Meta / Facebook** (optional)

1. Meta for Developers -> create app -> add the **Facebook Login** product.
2. Add a valid OAuth redirect URI: `<BASE_URL>/accounts/facebook/login/callback/`
3. Put the app in **Live** mode (in dev mode only admins/testers can sign in).
4. Copy the app ID and secret:

```
META_APP_ID=...
META_APP_SECRET=...
```

Credentials are wired as settings-based provider apps read from env — never add
the same provider as a SocialApp row in the Django admin (allauth raises
`MultipleObjectsReturned`). A provider with no credentials is automatically
hidden from the login page. Clicking a provider button redirects straight to
the provider's consent page (`SOCIALACCOUNT_LOGIN_ON_GET=True`).

## Billing — Stripe subscriptions only

`billing/tiers.py` holds the three plans (Starter, Growth, Scale). Price IDs
come from env and form the server-side allowlist (`PLAN_BY_SLUG` /
`STRIPE_PLAN_PRICES` in settings). The client only ever sends a plan slug.
Checkouts are always `mode="subscription"`.

```
STRIPE_SECRET_KEY=...
STRIPE_WEBHOOK_SECRET=...
STRIPE_PRICE_STARTER=...
STRIPE_PRICE_GROWTH=...
STRIPE_PRICE_SCALE=...
```

Create one recurring **subscription** price per plan in Stripe and paste its ID
into the matching variable. `STRIPE_PUBLISHABLE_KEY` is not needed: hosted
Checkout and the Customer Portal redirect via server-created URLs.

Webhook endpoint: `/billing/webhooks/stripe/` — signature verified before
parsing, idempotent via `WebhookEvent`, subscription state re-fetched from
Stripe, old events ignored. Handles `checkout.session.completed`,
`customer.subscription.created/updated/deleted`, `invoice.paid`,
`invoice.payment_failed`. Test locally with:

```bash
stripe listen --forward-to localhost:8000/billing/webhooks/stripe/
```

Entitlement lives in one place: `user.has_active_subscription()` /
`user.current_plan()` (`billing/entitlements.py`). `active` and `trialing`
grant access (also when `cancel_at_period_end` is true, until
`current_period_end`); `past_due` grants access with a banner; every other
status grants nothing.

## Storage — Cloudflare R2

Private bucket, S3-compatible. Production requires all four variables:

```
R2_ACCESS_KEY_ID=...
R2_SECRET_ACCESS_KEY=...
R2_BUCKET_NAME=...
R2_ENDPOINT_URL=https://<account_id>.r2.cloudflarestorage.com
```

Upload limits (optional overrides, bytes):

```
MAX_UPLOAD_BYTES=26214400               # default 25 MB per file
MAX_STORAGE_BYTES_PER_USER=2147483648   # default 2 GB per user
```

In dev with these unset, uploads go to local disk (`FileSystemStorage`).

R2 specifics handled for you: region `auto`, path-style addressing, no ACLs.
Flow: `POST /uploads/initiate/` (validates extension + content type + size +
quota, returns a presigned PUT scoped to the exact key and content type) ->
browser PUTs to R2 -> `POST /uploads/complete/` (server confirms via
`head_object` that the object exists, size is within the limit and content type
matches, then marks it `ready`). Downloads use short-lived presigned GET URLs
after an ownership check. Deletion removes the R2 object first, then the row.

Bucket setup: keep the bucket **private** (no public access). Add a CORS rule
allowing `PUT` from your app origin (no wildcard origin), with
`Content-Type` allowed. A daily Beat task (`uploads.tasks.cleanup_stale_uploads`)
expires stale `pending` uploads after 24h and deletes orphan R2 objects.

## Email

Gmail SMTP is pre-wired; in `DEBUG` the console backend is used so nothing is
ever sent during development.

```
EMAIL_HOST_USER=...          # a Gmail address
EMAIL_HOST_PASSWORD=...      # an app password, not the account password
DEFAULT_FROM_EMAIL=no-reply@example.com
```

## Redis / Celery

```
REDIS_URL=redis://localhost:6379/0
```

`REDIS_URL` is both the Celery broker and the cache backend (rate limiting).
Leave it empty in dev (`DEBUG=True`): tasks run eager inline and cache uses
locmem. In production it is required. Optional: `CELERY_TASK_TIME_LIMIT`,
`CELERY_TASK_SOFT_TIME_LIMIT`.

Run workers and the scheduler (systemd units in
[Deployment](deployment.md)):

```bash
celery -A proj worker -l info
celery -A proj beat -l info
python manage.py check_redis
```

## Error tracking

```
SENTRY_DSN=          # optional; when set, initialises Sentry (Django + Celery)
```
