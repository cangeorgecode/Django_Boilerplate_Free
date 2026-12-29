import logging
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

import stripe

from . import tiers
from .models import Subscription
from .services import stripe_gateway

logger = logging.getLogger(__name__)


def pricing(request):
    plan_cards = [
        {**tier, "configured": tiers.plan_configured(tier["slug"])}
        for tier in tiers.TIERS
    ]
    return render(
        request,
        "billing/pricing.html",
        {
            "plan_cards": plan_cards,
            "billing_configured": tiers.stripe_configured(),
        },
    )


@login_required
@require_POST
def checkout(request, plan_slug):
    if plan_slug not in tiers.TIER_BY_SLUG:
        return HttpResponseBadRequest("Unknown plan.")
    if not tiers.stripe_configured():
        messages.error(request, "Billing is not configured yet. Please try again later.")
        return redirect("billing:pricing")
    if not tiers.plan_configured(plan_slug):
        messages.error(request, "This plan is not available yet. Please try again later.")
        return redirect("billing:pricing")

    success_url = request.build_absolute_uri(reverse("billing:checkout_success"))
    cancel_url = request.build_absolute_uri(reverse("billing:pricing"))

    try:
        checkout_url = stripe_gateway.create_checkout(
            user=request.user,
            plan_slug=plan_slug,
            price_id=tiers.stripe_price_id(plan_slug),
            success_url=success_url,
            cancel_url=cancel_url,
        )
    except Exception:
        logger.exception("checkout creation failed for plan=%s user=%s", plan_slug, request.user.pk)
        messages.error(request, "Could not start checkout. Please try again later.")
        return redirect("billing:pricing")

    return redirect(checkout_url)


def checkout_success(request):
    return render(request, "billing/checkout_success.html")


def checkout_cancel(request):
    return render(request, "billing/checkout_cancel.html")


@login_required
def manage(request):
    subscriptions = request.user.subscriptions.order_by("-created_at")
    return render(
        request,
        "billing/manage.html",
        {"subscriptions": subscriptions, "billing_configured": tiers.stripe_configured()},
    )


@csrf_exempt
def stripe_webhook(request):
    if request.method != "POST":
        return HttpResponseBadRequest("POST required")
    try:
        event = stripe_gateway.verify_signature(
            request.body, request.headers.get("Stripe-Signature", "")
        )
    except (ValueError, stripe.error.SignatureVerificationError):
        logger.warning("Stripe webhook rejected: bad signature")
        return HttpResponse("invalid signature", status=400)

    try:
        _handle_stripe_event(event)
    except Exception:
        logger.exception("Stripe event handling failed event_id=%s", event.get("id"))
        return HttpResponse(status=500)
    return HttpResponse(status=200)


def _handle_stripe_event(event):
    from django.contrib.auth.models import User
    from django.utils.dateparse import parse_datetime

    event_type = event["type"]
    data = event["data"]["object"]

    if event_type == "checkout.session.completed":
        if data.get("mode") != "subscription":
            return
        metadata = data.get("metadata") or {}
        try:
            user = User.objects.get(pk=int(metadata.get("user_id")))
        except (TypeError, ValueError, User.DoesNotExist):
            return
        Subscription.objects.update_or_create(
            stripe_subscription_id=str(data.get("subscription")),
            defaults={
                "user": user,
                "plan": metadata.get("plan", ""),
                "status": Subscription.Status.ACTIVE,
            },
        )
    elif event_type.startswith("customer.subscription."):
        meta = data.get("metadata") or {}
        sub_id = str(data.get("id") or "")
        if not sub_id:
            return
        subscription = Subscription.objects.filter(stripe_subscription_id=sub_id).first()
        if subscription is None:
            try:
                user = User.objects.get(pk=int(meta.get("user_id")))
            except (TypeError, ValueError, User.DoesNotExist):
                return
            subscription = Subscription(stripe_subscription_id=sub_id, user=user)
        status = data.get("status", "")
        if status not in Subscription.Status.values:
            status = Subscription.Status.CANCELED
        price_id = ""
        items = (data.get("items") or {}).get("data") or []
        if items:
            price_id = (items[0].get("price") or {}).get("id") or ""
        subscription.status = status
        subscription.stripe_price_id = price_id
        subscription.plan = tiers.plan_by_price_id(price_id) or meta.get("plan", "")
        subscription.cancel_at_period_end = bool(data.get("cancel_at_period_end"))
        ts = data.get("current_period_end")
        if ts:
            from datetime import datetime, timezone
            subscription.current_period_end = datetime.fromtimestamp(int(ts), tz=timezone.utc)
        subscription.save()
