"""Entitlement — the single place feature gating reads from. Reads only our DB."""
from . import tiers
from .models import Subscription

# Statuses that grant access. past_due keeps access during Stripe's retry
# window (a payment-failed banner is shown).
ACCESS_STATUSES = (
    Subscription.Status.ACTIVE,
    Subscription.Status.TRIALING,
    Subscription.Status.PAST_DUE,
)


def access_subscription(user):
    """The subscription currently granting access, or None."""
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return (
        Subscription.objects.filter(
            user=user,
            status__in=ACCESS_STATUSES,
            plan__in=tiers.TIER_SLUGS,
        )
        .order_by("-updated_at")
        .first()
    )


def has_active_subscription(user):
    return access_subscription(user) is not None


def current_plan(user):
    sub = access_subscription(user)
    return sub.plan if sub else ""


def payment_failed(user):
    """True when the user has access but a past_due subscription needs payment."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return Subscription.objects.filter(
        user=user, status=Subscription.Status.PAST_DUE
    ).exists()
