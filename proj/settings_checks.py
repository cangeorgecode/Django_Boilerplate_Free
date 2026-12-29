"""Production configuration validation.

Called at settings import when DEBUG is False. Raises ImproperlyConfigured
listing every missing/invalid variable. Exposed as a pure function so tests
can call it with a fake env dict.
"""
from django.core.exceptions import ImproperlyConfigured

DEV_SECRET_KEY = "django-insecure-local-dev-only-not-for-production"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "[::1]", "testserver"}

REQUIRED_GROUPS = {
    "Postgres": ("DB_ENGINE", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST"),
    "Redis": ("REDIS_URL",),
    "R2": ("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME", "R2_ENDPOINT_URL"),
    "Stripe": (
        "STRIPE_SECRET_KEY",
        "STRIPE_WEBHOOK_SECRET",
        "STRIPE_PRICE_STARTER",
        "STRIPE_PRICE_GROWTH",
        "STRIPE_PRICE_SCALE",
    ),
}


def validate_core_settings(env):
    """Return a list of problems; raises ImproperlyConfigured if any."""
    problems = []

    secret = env.get("SECRET_KEY", "")
    if not secret or secret == DEV_SECRET_KEY:
        problems.append("SECRET_KEY (non-empty, not the dev fallback)")

    hosts = [h.strip() for h in (env.get("ALLOWED_HOSTS") or "").split(",") if h.strip()]
    real_hosts = [h for h in hosts if h not in LOCAL_HOSTS]
    if not real_hosts:
        problems.append("ALLOWED_HOSTS (must include your real domain)")

    base_url = env.get("BASE_URL", "")
    if not base_url.startswith("https://"):
        problems.append("BASE_URL (must be an https:// URL)")

    for group, names in REQUIRED_GROUPS.items():
        for name in names:
            if not env.get(name):
                problems.append(f"{name} ({group})")

    if env.get("DB_ENGINE", "").lower() != "postgres":
        problems.append("DB_ENGINE (must be 'postgres' in production)")

    if problems:
        raise ImproperlyConfigured(
            "Production configuration incomplete. Missing or invalid: "
            + "; ".join(problems)
        )
    return True
