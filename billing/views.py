import logging

import stripe
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import tiers
from .models import StripeCustomer, Subscription, WebhookEvent
from .services import stripe_gateway

logger = logging.getLogger(__name__)

HANDLED_EVENT_TYPES = {
    "checkout.session.completed",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "invoice.paid",
    "invoice.payment_failed",
}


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
    customer = StripeCustomer.objects.filter(user=request.user).first()

    try:
        checkout_url = stripe_gateway.create_checkout(
            user=request.user,
            plan_slug=plan_slug,
            price_id=tiers.stripe_price_id(plan_slug),
            success_url=success_url,
            cancel_url=cancel_url,
            customer_id=customer.stripe_customer_id if customer else None,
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
        {
            "subscriptions": subscriptions,
            "billing_configured": tiers.stripe_configured(),
            "has_customer": hasattr(request.user, "stripe_customer"),
        },
    )


@login_required
@require_POST
def portal(request):
    customer = StripeCustomer.objects.filter(user=request.user).first()
    if customer is None:
        messages.error(request, "No billing account yet. Subscribe to a plan first.")
        return redirect("billing:manage")
    return_url = request.build_absolute_uri(reverse("billing:manage"))
    try:
        url = stripe_gateway.create_portal_session(
            customer_id=customer.stripe_customer_id, return_url=return_url
        )
    except Exception:
        logger.exception("portal session failed for user=%s", request.user.pk)
        messages.error(request, "Could not open the billing portal. Please try again later.")
        return redirect("billing:manage")
    return redirect(url)


# --------------------------------------------------------------------------
# Webhook — signature verified BEFORE parsing; idempotent via WebhookEvent
# --------------------------------------------------------------------------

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

    event_id = event.get("id") or ""
    event_type = event.get("type") or ""
    if not event_id:
        return HttpResponseBadRequest("missing event id")

    record, created = WebhookEvent.objects.get_or_create(
        stripe_event_id=event_id,
        defaults={"type": event_type, "payload": dict(event)},
    )
    if not created and record.processed:
        logger.info("Stripe webhook duplicate event_id=%s type=%s", event_id, event_type)
        return HttpResponse(status=200)

    try:
        _handle_stripe_event(event)
    except Exception:
        logger.exception("Stripe event handling failed event_id=%s type=%s", event_id, event_type)
        # processed stays False so Stripe's redelivery retries the handler.
        return HttpResponse(status=500)

    record.processed = True
    record.type = event_type
    record.save(update_fields=["processed", "type"])
    return HttpResponse(status=200)


def _handle_stripe_event(event):
    event_type = event.get("type") or ""
    obj = (event.get("data") or {}).get("object") or {}
    event_created = int(event.get("created") or 0)

    if event_type == "checkout.session.completed":
        if obj.get("mode") != "subscription":
            logger.info("Stripe checkout ignored: non-subscription mode")
            return
        metadata = obj.get("metadata") or {}
        customer_id = obj.get("customer")
        user = _resolve_user(
            user_id=metadata.get("user_id"),
            customer_id=customer_id,
            email=(obj.get("customer_details") or {}).get("email") or obj.get("customer_email"),
        )
        if user is None:
            logger.warning("Stripe checkout event without resolvable user")
            return
        if customer_id:
            _link_customer(user, customer_id)
        sub_id = obj.get("subscription")
        if sub_id:
            _sync_subscription(
                sub_id,
                event_created=event_created,
                fallback_user=user,
                fallback_plan=metadata.get("plan", ""),
            )
        return

    if event_type in (
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    ):
        sub_id = obj.get("id")
        if sub_id:
            _sync_subscription(sub_id, event_created=event_created)
        return

    if event_type in ("invoice.paid", "invoice.payment_failed"):
        sub_id = obj.get("subscription")
        if sub_id:
            _sync_subscription(sub_id, event_created=event_created)
        else:
            logger.info("Stripe invoice event without subscription: %s", event_type)
        return

    logger.info("Stripe event ignored (unhandled type): %s", event_type)


def _link_customer(user, customer_id):
    customer_id = str(customer_id or "")
    if not customer_id:
        return None
    existing = StripeCustomer.objects.filter(stripe_customer_id=customer_id).first()
    if existing:
        if existing.user_id != user.pk:
            logger.warning("Stripe customer %s already linked to another user", customer_id)
        return existing
    linked = StripeCustomer.objects.filter(user=user).first()
    if linked:
        if linked.stripe_customer_id != customer_id:
            logger.warning("User %s already has a different Stripe customer", user.pk)
        return linked
    return StripeCustomer.objects.create(user=user, stripe_customer_id=customer_id)


def _resolve_user(*, user_id=None, customer_id=None, email=None):
    if user_id:
        try:
            return User.objects.get(pk=int(user_id))
        except (TypeError, ValueError, User.DoesNotExist):
            pass
    if customer_id:
        linked = StripeCustomer.objects.filter(stripe_customer_id=str(customer_id)).first()
        if linked:
            return linked.user
    if customer_id and not email:
        try:
            email = (stripe_gateway.retrieve_customer(customer_id) or {}).get("email")
        except Exception:
            logger.warning("Could not retrieve Stripe customer %s", customer_id)
    if email:
        return User.objects.filter(email__iexact=email).order_by("pk").first()
    return None


def _sync_subscription(sub_id, *, event_created, fallback_user=None, fallback_plan=""):
    """Re-fetch the subscription from Stripe and write its current state."""
    sub_id = str(sub_id or "")
    if not sub_id:
        return
    existing = Subscription.objects.filter(stripe_subscription_id=sub_id).first()
    if (
        existing
        and existing.last_event_created
        and event_created
        and event_created < existing.last_event_created
    ):
        logger.info("Stripe event older than stored state ignored for sub=%s", sub_id)
        return

    remote = stripe_gateway.retrieve_subscription(sub_id)
    if remote is None:
        logger.warning("Stripe subscription %s not found", sub_id)
        return

    metadata = remote.get("metadata") or {}
    customer_id = remote.get("customer")

    user = existing.user if existing else fallback_user
    if user is None:
        user = _resolve_user(
            user_id=metadata.get("user_id"),
            customer_id=customer_id,
        )
    if user is None:
        logger.warning("Stripe subscription %s without resolvable user", sub_id)
        return
    if customer_id:
        _link_customer(user, customer_id)

    price_id = ""
    items = (remote.get("items") or {}).get("data") or []
    if items:
        price_id = ((items[0] or {}).get("price") or {}).get("id") or ""
    plan = tiers.plan_by_price_id(price_id)
    if not plan:
        logger.warning("Stripe subscription %s has unknown price %r", sub_id, price_id)

    status = remote.get("status") or ""
    if status not in Subscription.Status.values:
        logger.warning("Stripe subscription %s has unknown status %r", sub_id, status)
        status = Subscription.Status.CANCELED

    subscription = existing or Subscription(
        stripe_subscription_id=sub_id, user=user
    )
    subscription.user = user
    subscription.stripe_price_id = price_id
    subscription.plan = plan
    subscription.status = status
    subscription.cancel_at_period_end = bool(remote.get("cancel_at_period_end"))
    period_end = remote.get("current_period_end")
    if period_end:
        subscription.current_period_end = timezone.datetime.fromtimestamp(
            int(period_end), tz=timezone.UTC
        )
    if event_created:
        subscription.last_event_created = event_created
    subscription.save()
    return subscription
