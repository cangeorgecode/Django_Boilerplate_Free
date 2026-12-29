from .entitlements import has_active_subscription, current_plan, payment_failed


def billing_status(request):
    user = getattr(request, "user", None)
    return {
        "payment_failed": payment_failed(user),
        "has_active_subscription": has_active_subscription(user),
        "current_plan": current_plan(user),
    }
