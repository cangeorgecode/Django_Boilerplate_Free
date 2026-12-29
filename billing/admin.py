from django.contrib import admin

from .models import Subscription


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "plan", "status", "current_period_end", "cancel_at_period_end", "updated_at")
    list_filter = ("status", "plan")
    search_fields = ("user__email", "user__username", "stripe_subscription_id")
    readonly_fields = ("stripe_subscription_id", "stripe_price_id", "created_at", "updated_at")
