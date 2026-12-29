"""Stripe gateway — subscriptions only, hosted Checkout + Customer Portal."""
import stripe
from django.conf import settings


def _configure():
    stripe.api_key = settings.STRIPE_SECRET_KEY


def verify_signature(payload: bytes, sig_header: str):
    """Returns the verified event or raises stripe.error.SignatureVerificationError."""
    return stripe.Webhook.construct_event(
        payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
    )


def create_checkout(*, user, plan_slug, price_id, success_url, cancel_url, customer_id=None):
    """Create a subscription-mode Checkout Session. Returns the hosted URL."""
    _configure()
    customer_args = (
        {"customer": str(customer_id)}
        if customer_id
        else {"customer_email": user.email or None}
    )
    session = stripe.checkout.Session.create(
        mode="subscription",
        **customer_args,
        client_reference_id=str(user.pk),
        line_items=[{"price": price_id, "quantity": 1}],
        metadata={"user_id": str(user.pk), "plan": plan_slug},
        subscription_data={"metadata": {"user_id": str(user.pk), "plan": plan_slug}},
        success_url=success_url,
        cancel_url=cancel_url,
    )
    return session.url


def retrieve_subscription(subscription_id):
    """Fetch current subscription state from Stripe (source of truth)."""
    _configure()
    return stripe.Subscription.retrieve(str(subscription_id))


def retrieve_customer(customer_id):
    _configure()
    return stripe.Customer.retrieve(str(customer_id))


def create_portal_session(*, customer_id, return_url):
    _configure()
    session = stripe.billing_portal.Session.create(
        customer=str(customer_id),
        return_url=return_url,
    )
    return session.url
