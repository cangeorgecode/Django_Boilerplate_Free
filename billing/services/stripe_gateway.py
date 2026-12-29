"""Stripe gateway — subscriptions only."""
import stripe
from django.conf import settings


def _configure():
    stripe.api_key = settings.STRIPE_SECRET_KEY


def verify_signature(payload: bytes, sig_header: str):
    """Returns the verified event or raises stripe.error.SignatureVerificationError."""
    return stripe.Webhook.construct_event(
        payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
    )


def create_checkout(*, user, plan_slug, price_id, success_url, cancel_url):
    """Create a subscription-mode Checkout Session. Returns the hosted URL."""
    _configure()
    session = stripe.checkout.Session.create(
        mode="subscription",
        customer_email=user.email or None,
        client_reference_id=str(user.pk),
        line_items=[{"price": price_id, "quantity": 1}],
        metadata={"user_id": str(user.pk), "plan": plan_slug},
        success_url=success_url,
        cancel_url=cancel_url,
    )
    return session.url
