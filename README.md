# DJ Boilerplate

**A Django boilerplate for solo SaaS developers.** Sign-in, Stripe
subscriptions, background jobs, file uploads, security, SEO and tests —
already wired together in one repo, with 85 passing tests.

You bring the idea; this is the plumbing.

- Live landing page: `/`
- Repo: https://github.com/cangeorgecode/Django_Boilerplate_Free
- Launch thread: https://www.reddit.com/r/django/comments/1j9jyc4/13_months_into_django_built_a_boilerplate_to_share/

## What is in the core

| Component | What you get |
|-----------|--------------|
| Auth | Google + Meta social login via django-allauth. No password logins, credentials from env, no DB provider rows. |
| Payments | Stripe subscriptions only: three plans (Starter, Growth, Scale), hosted Checkout, Customer Portal, signature-verified idempotent webhooks, one entitlement function (`user.has_active_subscription()` / `user.current_plan()`). |
| Background jobs | Celery + Redis broker, Beat scheduler, one generic example task with bounded retries, exponential backoff, `acks_late`, time limits and idempotent runs. |
| File uploads | Private Cloudflare R2 bucket, presigned direct uploads, server-side completion check, per-user scoping, storage quota, delete-object-then-row and a daily cleanup task. |
| Security | Production startup check that lists missing env vars, rate limiting on login and public pages, HSTS, secure cookies, CSRF protection. |
| SEO | Unique titles/meta, canonical, Open Graph, `sitemap.xml`, `robots.txt`, noindex on every app page. |
| Frontend | Tailwind 4 + daisyUI 5 + HTMX: marketing pages, an app shell with sidebar/drawer, light/dark theme toggle, reusable partials (alerts, form fields, empty states, tables), HTMX forms/search/pagination and modal confirmations. |
| Ops | Email pre-wired (console in dev, SMTP in prod), Sentry via `SENTRY_DSN`, gunicorn + nginx + systemd units in `docs/deployment.md`. |
| Tests | 85 tests covering billing, uploads, jobs, SEO, rate limits and the production config check. |

Deliberately **not** included: Lemon Squeezy, credits/top-ups, one-off
payments, password login/reset, media or transcription pipelines, Docker.
The repo stays small on purpose.

## Requirements

- Python 3.12+ (tested on 3.14)
- Node.js 18+ — only to build the Tailwind CSS once (or after template changes)
- Production only: Postgres, Redis, a private Cloudflare R2 bucket, a Stripe account

## Installation (local development)

```bash
# 1. Clone the repo
git clone https://github.com/cangeorgecode/Django_Boilerplate_Free.git
cd Django_Boilerplate_Free

# 2. Create a virtualenv and install Python dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Create your environment file
cp .env.example .env

# 4. Build the frontend CSS (Tailwind + daisyUI)
cd theme/static_src
npm install
npm run build          # use "npm run dev" while editing templates
cd ../..

# 5. Set up the database and run the tests
python manage.py migrate
python manage.py test

# 6. Run it
python manage.py runserver 8000
```

Open http://localhost:8000 (landing page) and
http://localhost:8000/accounts/login/ (login page).

With `DEBUG=True` (the `.env.example` default) local dev works with zero
external services: SQLite, local-disk uploads, eager Celery tasks, console
email. Each piece switches to its production backend when its env vars are
set.

## How to use it

1. **Write your idea down** — one paragraph: who it is for and what one thing
   it does.
2. **Clone the boilerplate** — install, migrate, run the tests so you have a
   green baseline.
3. **Hand the repo and the idea to an AI coding agent** (Claude Code, Cursor,
   Codex, etc.). The repo includes `AGENTS.md`, which tells the agent the
   commands, the app layout and the rules: add new apps, do not rewrite the
   core, gate paid features with `has_active_subscription()`, scope every
   query to the user, keep the tests green.
   A ready-to-paste prompt lives at http://localhost:8000/ai-prompt/.
4. **Build your product** as new Django apps on top of the core. Use
   `uploads.UploadedFile` for user files and `jobs.Job` as the pattern for
   background work.
5. **Deploy** with gunicorn + nginx + systemd (web, worker, beat); the exact
   units and env vars are in `docs/deployment.md`. With `DEBUG=False` the app
   refuses to start without Postgres, Redis, R2, Stripe and a real
   `SECRET_KEY`/domain/https `BASE_URL`, listing exactly what is missing.

Adding your product on top of the boilerplate is verified and covered by the
test suite. Porting an existing codebase under it is a manual copy into new
apps; there is no one-command merge.

## Running worker + beat locally

Install and start Redis, then set `REDIS_URL=redis://localhost:6379/0` in
`.env`:

```bash
celery -A proj worker -l info     # terminal 1
celery -A proj beat -l info       # terminal 2
python manage.py check_redis      # health check
```

Without `REDIS_URL` (and `DEBUG=True`) tasks run inline in the web process.

## Local webhooks

```bash
stripe listen --forward-to localhost:8000/billing/webhooks/stripe/
```

Copy the printed `whsec_...` into `STRIPE_WEBHOOK_SECRET` and restart.

## Documentation

- [Getting Started](docs/getting-started.md) — install, run, test
- [Configuration](docs/configuration.md) — every environment variable and how to get the real credentials
- [Architecture](docs/architecture.md) — how the apps fit together
- [Deployment](docs/deployment.md) — Postgres, Redis, R2, systemd units, Stripe
- [AGENTS.md](AGENTS.md) — instructions for AI coding agents working in this repo

## Placeholders to replace before launch

- FAQ/About support email: `hello@example.com`
- FAQ refund statement ("14 days, no questions asked") — use your real policy
- `core/context_processors.py` site name/SEO copy, `billing/tiers.py` plan names and prices
- Footer tagline and landing page copy

## Licence

See the repository on GitHub for the licence terms.
