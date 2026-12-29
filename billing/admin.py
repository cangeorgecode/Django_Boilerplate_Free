from django.contrib import admin

from .models import StripeCustomer, Subscription, WebhookEvent


@admin.register(StripeCustomer)
class StripeCustomerAdmin(admin.ModelAdmin):
    list_display = ("user", "stripe_customer_id", "created_at")
    search_fields = ("user__email", "stripe_customer_id")
    readonly_fields = ("created_at",)


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "plan", "status", "current_period_end", "cancel_at_period_end", "updated_at")
    list_filter = ("status", "plan")
    search_fields = ("user__email", "user__username", "stripe_subscription_id")
    readonly_fields = ("stripe_subscription_id", "stripe_price_id", "created_at", "updated_at")


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ("stripe_event_id", "type", "processed", "created_at")
    list_filter = ("processed", "type")
    search_fields = ("stripe_event_id",)
    readonly_fields = ("stripe_event_id", "type", "payload", "processed", "created_at")
