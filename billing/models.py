from django.contrib.auth.models import User
from django.db import models


class StripeCustomer(models.Model):
    """Maps a Django user to their Stripe customer id."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="stripe_customer")
    stripe_customer_id = models.CharField(max_length=191, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} -> {self.stripe_customer_id}"


class Subscription(models.Model):
    """A user's Stripe subscription (single provider)."""

    class Status(models.TextChoices):
        TRIALING = "trialing"
        ACTIVE = "active"
        PAST_DUE = "past_due"
        CANCELED = "canceled"
        UNPAID = "unpaid"
        INCOMPLETE = "incomplete"
        INCOMPLETE_EXPIRED = "incomplete_expired"
        PAUSED = "paused"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="subscriptions")
    stripe_subscription_id = models.CharField(max_length=191, unique=True)
    stripe_price_id = models.CharField(max_length=191, blank=True, default="")
    plan = models.CharField(max_length=20, blank=True, default="")
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.INCOMPLETE)
    cancel_at_period_end = models.BooleanField(default=False)
    current_period_end = models.DateTimeField(null=True, blank=True)
    # Stripe event `created` timestamp of the last applied event; older events
    # are ignored so out-of-order delivery cannot roll state backwards.
    last_event_created = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} — {self.plan or 'plan'}:{self.stripe_subscription_id} ({self.status})"


class WebhookEvent(models.Model):
    """Idempotency guard: one row per Stripe event id. processed=True only
    after the handler succeeds; a redelivery of an unprocessed event retries."""

    stripe_event_id = models.CharField(max_length=191, unique=True)
    type = models.CharField(max_length=191, blank=True, default="")
    payload = models.JSONField(default=dict, blank=True)
    processed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.stripe_event_id} ({self.type}) processed={self.processed}"
