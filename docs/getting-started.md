# Getting Started

**djbp_free** is a lean Django SaaS boilerplate: auth, Stripe subscriptions,
background jobs, R2 uploads, security and SEO defaults — wired together so you
can start building your product on day one.

Local development needs **zero external services**: SQLite, local-disk uploads,
eager Celery tasks and a console email backend are the defaults when
`DEBUG=True`. Each piece upgrades to a real backend (Postgres, Cloudflare R2,
Redis + Celery, Stripe, Gmail SMTP, Sentry) by filling in environment
variables.

## Stack

| Layer      | Choice                                                       |
|------------|--------------------------------------------------------------|
| Framework  | Django 6.0, Python 3.12+                                     |
| Auth       | django-allauth 65 — social login only (Google/Meta)          |
| Frontend   | Tailwind CSS v4 + daisyUI 5 + HTMX                           |
| Database   | SQLite in dev, Postgres in production                        |
| Storage    | Cloudflare R2 (private bucket) in production, local disk dev |
| Billing    | Stripe subscriptions only, three plans                       |
| Jobs       | Celery + Redis (eager inline in dev)                         |
| Errors     | Sentry via `SENTRY_DSN` (optional)                           |

## Prerequisites

- **Python 3.12+** (3.14 works)
- **Node.js 18+** — only needed once, to build the Tailwind/daisyUI CSS
- For production only: Postgres, Redis, a Cloudflare R2 bucket, Stripe account

## Install

```bash
# 1. Clone and enter the project
cd djbp_free

# 2. Create a virtualenv and install Python dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Create your environment file from the template
cp .env.example .env

# 4. Build the frontend CSS (Tailwind + daisyUI)
cd theme/static_src
npm install
npm run build          # one-time production build
# npm run dev          # watch mode while you edit templates
cd ../..

# 5. Set up the database and static files
python manage.py migrate

# 6. Run it
python manage.py runserver
```

Open http://localhost:8000 — you should see the landing page, and
http://localhost:8000/accounts/login/ the login page.

## Smoke test

```bash
python manage.py check    # zero issues expected
python manage.py test     # the shipped test suite
```

## What works out of the box

- Landing page, pricing page (3 plans), login page, dashboard, terms, privacy
- Google sign-in — works as soon as `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`
  are set (see [Configuration](configuration.md))
- Stripe subscription checkout, Customer Portal and webhooks — work once the
  Stripe variables are set
- Uploads page — presigned direct upload to R2 in production, local disk in dev
- Generic example job — demonstrates the Celery task pattern

## Notes for contributors

- **`.env` is loaded via python-dotenv at settings import time.** Shell-exported
  variables take precedence over `.env` (override=False) — unset a var in your
  shell if you want the `.env` value to apply.
- **`DEBUG=True` is required for local development.** With `DEBUG=False` the
  settings enforce production security (SSL redirects, secure cookies) and the
  startup config check.
- **Tailwind v4 is CSS-first.** Class sources are declared in
  `theme/static_src/src/styles.css` via `@source`. After editing templates with
  new utility classes, rebuild (`npm run build`) or run watch mode.
- **Static files in production use a manifest.** Run
  `python manage.py collectstatic --noinput` before deploys and before running
  tests against prod-like settings.
- **Port 8000 may be taken** on shared machines — `python manage.py runserver
  8001` works the same.

## Next steps

- [Configuration](configuration.md) — every environment variable and how to get
  the real credentials
- [Architecture](architecture.md) — how the apps fit together
- [Deployment](deployment.md) — production checklist
