from django.contrib.auth.models import User
from django.db import models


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
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} — {self.plan or 'plan'}:{self.stripe_subscription_id} ({self.status})"
