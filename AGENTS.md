# AGENTS.md — instructions for AI coding agents

This repo is **DJ Boilerplate**: a Django 6 SaaS starter for solo developers.
The core (auth, Stripe subscriptions, Celery jobs, R2 uploads, security, SEO)
is finished and tested. Your job is to add the user's product on top of it
without breaking the core.

## Commands

```bash
source .venv/bin/activate          # or create it: python3 -m venv .venv
python manage.py test              # must stay green; 70 tests at the start
python manage.py migrate
python manage.py makemigrations <app>
python manage.py runserver 8000
```

Dev needs no external services (SQLite, local disk, eager Celery). Do not
require Postgres, Redis, R2 or Stripe keys to run tests.

## Where things live

| App        | What it does                                                        |
|------------|---------------------------------------------------------------------|
| `core`     | Base template, public pages, SEO context/sitemap, `check_redis` command |
| `accounts` | Social auth (allauth, Google + Meta), profile, staff email page     |
| `billing`  | Plans (`tiers.py`), Stripe checkout, webhook handler, entitlements  |
| `uploads`  | `UploadedFile`: presigned R2 flow, quota, cleanup task              |
| `jobs`     | Example `Job` model + `process_upload` Celery task                  |

## Rules

1. **Add new apps; do not rewrite core apps.** Create `<yourapp>/` with models,
   views, urls, templates and tests. Register it in `proj/settings.py` and
   `proj/urls.py`.
2. **Gate paid features with `request.user.has_active_subscription()` and
   `request.user.current_plan()`** (`billing/entitlements.py`). Never invent a
   second access check.
3. **Scope every user query by `request.user`.** No object lookups by pk
   without an ownership filter.
4. **Do not add a second payment provider, credits ledger, password auth, or
   Docker requirement.** They were removed on purpose.
5. **New settings come from env with a safe dev default** and must be added to
   `.env.example` plus `proj/settings_checks.py` if production requires them.
6. **Any new page that should be public/indexed** must be added to
   `core/context_processors.PUBLIC_PAGES`; everything else is noindex.
7. **Run `python manage.py test` before you finish.** Add tests for every new
   model, view and task you introduce. Keep existing tests passing untouched.
   Any test that renders a template must copy the `override_settings(...)`
   block from `billing/tests.py` (it swaps `staticfiles` to plain
   `StaticFilesStorage`, otherwise you hit "Missing staticfiles manifest
   entry") or you can run `python manage.py collectstatic --noinput` first.
8. **Template style**: extend `core/base.html`; use the existing palette
   (`primary` green, `secondary` terracotta, `accent` amber, `base-100`
   cream) and the helpers in `theme/static_src/src/styles.css` (`.ink-serif`,
   `.sticker`, `.brutal`, `.hand`). Rebuild CSS with
   `cd theme/static_src && npm run build` when you add new Tailwind classes.

## Suggested workflow for a new product

1. Read `README.md` and `docs/architecture.md`.
2. Create one app per domain concept (e.g. `recipes`, `invoices`).
3. Write models + migrations first, then views/templates, then tasks.
4. Use `uploaded_files` (FK to `uploads.UploadedFile`) for user files and
   `jobs.Job` as the template for background work.
5. Run the tests. Fix what you broke. Write tests for what you added.
