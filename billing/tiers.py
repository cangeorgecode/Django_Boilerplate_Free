"""Single source of truth for plan metadata. Price IDs and the allowlist live
in settings (PLAN_BY_SLUG / STRIPE_PLAN_PRICES), built from env. Pricing is
never taken from the client."""
from django.conf import settings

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
    """Price ID for a plan from the settings allowlist (empty when unset)."""
    return settings.PLAN_BY_SLUG.get((plan_slug or "").lower(), "")


def plan_by_price_id(price_id):
    """Reverse lookup: Stripe price ID -> plan slug (empty when unknown)."""
    return settings.STRIPE_PLAN_PRICES.get(str(price_id or ""), "")


def stripe_configured():
    return bool(settings.STRIPE_SECRET_KEY and settings.STRIPE_WEBHOOK_SECRET)


def plan_configured(plan_slug):
    return bool(stripe_price_id(plan_slug))
