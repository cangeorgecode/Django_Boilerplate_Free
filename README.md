# DJ Boilerplate — Django boilerplate for solo SaaS developers

A fresh-clone Django boilerplate with the infrastructure a small SaaS actually
needs, and nothing else to delete.

## What is in the core

- Django 6 + Postgres (SQLite in dev), server-rendered templates, Tailwind +
  DaisyUI + HTMX
- Auth via django-allauth: Google + Meta (Facebook), social-only, env-driven
  credentials (no DB SocialApp rows)
- **Stripe subscriptions only** — three plans (Starter, Growth, Scale), hosted
  Checkout, Customer Portal, signature-verified idempotent webhooks, one
  entitlement function
- **Celery + Redis** — broker, Beat scheduler, one generic example task with
  retries/backoff/`acks_late`/time limits and a daily cleanup task
- **Cloudflare R2 uploads** — private bucket, presigned direct uploads,
  server-side completion check, per-user scoping, quota, deletion, cleanup
- Logging/error tracking (Sentry via `SENTRY_DSN`), security defaults, rate
  limiting, technical SEO (titles, meta, canonical, OG, `sitemap.xml`,
  `robots.txt`, noindex on app pages)

Removed on purpose: Lemon Squeezy, credits/top-ups, one-off payments, any
media/transcription pipeline, PDF generation, spreadsheet import. If you need
those, build them in your app.

## Documentation

- [Getting Started](docs/getting-started.md) — install, run, test
- [Configuration](docs/configuration.md) — every environment variable and how
  to get the real credentials
- [Architecture](docs/architecture.md) — how the apps fit together
- [Deployment](docs/deployment.md) — Postgres, Redis, R2, systemd units, Stripe

## Quick start (local dev)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
cd theme/static_src && npm install && npm run build && cd ../..
python manage.py migrate
python manage.py test
python manage.py runserver 8000
```

Open http://localhost:8000 and http://localhost:8000/accounts/login/.

With `DEBUG=True` (the `.env.example` default) local dev works with zero
external services: SQLite, local-disk uploads, eager Celery tasks, console
email. Each piece switches to its production backend when its env vars are set.

## Running worker + beat locally

Install and start Redis, then set `REDIS_URL=redis://localhost:6379/0` in
`.env`:

```bash
celery -A proj worker -l info     # terminal 1
celery -A proj beat -l info       # terminal 2
python manage.py check_redis      # health check
```

Without `REDIS_URL` (and `DEBUG=True`) tasks run eager inline in the web
process.

## Local webhooks

```bash
stripe listen --forward-to localhost:8000/billing/webhooks/stripe/
```

Copy the printed `whsec_...` into `STRIPE_WEBHOOK_SECRET` and restart.

## Production

See [docs/deployment.md](docs/deployment.md). When `DEBUG=False` the app
refuses to start without Postgres, `REDIS_URL`, the four R2 variables, all
Stripe variables, a real `SECRET_KEY`, a real domain in `ALLOWED_HOSTS` and an
https `BASE_URL`; the error lists exactly which variables are missing.

## Breaking change

The pre-revision state (Lemon Squeezy, credits, top-ups, one-off payments,
media pipeline) is tagged `v1-pre-revision`. This revision is a breaking
change for a fresh clone only; there is no upgrade path for existing
deployments. Migrations were reset so a fresh clone migrates cleanly from zero.
