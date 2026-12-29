# Deployment

The app deploys like any Django project: gunicorn + nginx on a VPS (Linode,
DigitalOcean, Hetzner, ...). Production requires Postgres, Redis and Cloudflare
R2; the app refuses to start without them when `DEBUG=False`.

## Pre-flight checklist

1. **Real `SECRET_KEY`** — the dev fallback is insecure:
   `python -c "import secrets; print(secrets.token_urlsafe(64))"`
2. **`DEBUG=False`** in `.env` — enables the production security block and the
   startup config check (HSTS, secure cookies, SSL redirect, frame-deny).
3. **`BASE_URL`** — your real https domain (no trailing slash).
4. **`ALLOWED_HOSTS`** — your domain (comma-separated).
5. **`DB_ENGINE=postgres`** + credentials.
6. **`REDIS_URL`** — broker and cache.
7. **R2 variables** — `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`,
   `R2_BUCKET_NAME`, `R2_ENDPOINT_URL`.
8. **Stripe variables** — `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`,
   `STRIPE_PRICE_STARTER`, `STRIPE_PRICE_GROWTH`, `STRIPE_PRICE_SCALE`.
9. **OAuth redirect URIs** — add `https://<your-domain>/accounts/google/login/callback/`
   (and the facebook equivalent, if used) to the provider consoles.

## Build and collect static

```bash
cd theme/static_src && npm ci && npm run build && cd ../..
source .venv/bin/activate
python manage.py collectstatic --noinput
python manage.py migrate
```

WhiteNoise serves static files in production (manifest storage), so no nginx
static alias is required — proxy everything to gunicorn.

## systemd units

The repo has no Docker; run three systemd services on the VPS.

`/etc/systemd/system/djbp-web.service`:

```ini
[Unit]
Description=djbp web (gunicorn)
After=network.target

[Service]
User=www-data
WorkingDirectory=/srv/app
EnvironmentFile=/srv/app/.env
ExecStart=/srv/app/.venv/bin/gunicorn --bind 127.0.0.1:8000 proj.wsgi:application
Restart=always

[Install]
WantedBy=multi-user.target
```

`/etc/systemd/system/djbp-worker.service`:

```ini
[Unit]
Description=djbp Celery worker
After=network.target

[Service]
User=www-data
WorkingDirectory=/srv/app
EnvironmentFile=/srv/app/.env
ExecStart=/srv/app/.venv/bin/celery -A proj worker -l info
Restart=always

[Install]
WantedBy=multi-user.target
```

`/etc/systemd/system/djbp-beat.service`:

```ini
[Unit]
Description=djbp Celery beat
After=network.target

[Service]
User=www-data
WorkingDirectory=/srv/app
EnvironmentFile=/srv/app/.env
ExecStart=/srv/app/.venv/bin/celery -A proj beat -l info
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now djbp-web djbp-worker djbp-beat
```

nginx: proxy `/` to `127.0.0.1:8000`, set `X-Forwarded-Proto https` (the
settings read `SECURE_PROXY_SSL_HEADER`), and terminate TLS.

## Health checks

```bash
python manage.py check_redis                    # exits non-zero if Redis is down
celery -A proj inspect ping                     # worker answers over Redis
python manage.py check --deploy                 # act on security warnings
```

## After booting

- Hit `/accounts/login/` and complete a real Google sign-in.
- Create one Stripe subscription price per plan and paste the price IDs into
  `.env` (starter, growth, scale), then exercise a test checkout.
- Confirm webhook delivery to `/billing/webhooks/stripe/` (signature-verified,
  replay-safe) and test the Customer Portal button on `/billing/manage/`.
- Test an upload end to end (presigned PUT to R2, then complete/download).
