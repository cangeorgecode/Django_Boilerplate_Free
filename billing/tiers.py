"""Single source of truth for plans. Pricing is never taken from the client:
checkouts are created server-side from these slugs, and price IDs come from
the environment allowlist."""
import os

TIERS = [
    {
        "slug": "starter",
        "name": "Starter",
        "monthly_usd": 19,
        "badge": "",
        "blurb": "For trying things out",
    },
    {
        "slug": "growth",
        "name": "Growth",
        "monthly_usd": 45,
        "badge": "",
        "blurb": "Regular creators",
    },
    {
        "slug": "scale",
        "name": "Scale",
        "monthly_usd": 49,
        "badge": "Best Value",
        "blurb": "Serious output",
    },
]

TIER_BY_SLUG = {t["slug"]: t for t in TIERS}
TIER_SLUGS = list(TIER_BY_SLUG.keys())


def stripe_price_id(plan_slug):
    """Price ID for a plan, from env (STRIPE_PRICE_STARTER etc.)."""
    slug = (plan_slug or "").lower()
    if slug not in TIER_BY_SLUG:
        return ""
    return os.getenv(f"STRIPE_PRICE_{slug.upper()}", "")


def plan_by_price_id(price_id):
    """Reverse lookup: Stripe price ID -> plan slug (empty when unknown)."""
    price_id = str(price_id or "")
    if not price_id:
        return ""
    for slug in TIER_SLUGS:
        if stripe_price_id(slug) == price_id:
            return slug
    return ""


def stripe_configured():
    return all(os.getenv(k) for k in ("STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"))


def plan_configured(plan_slug):
    return bool(stripe_price_id(plan_slug))
