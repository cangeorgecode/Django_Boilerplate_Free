import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import StripeCustomer, Subscription, WebhookEvent

PLAN_PRICES = {
    "starter": "price_starter",
    "growth": "price_growth",
    "scale": "price_scale",
}

TEST_SETTINGS = override_settings(
    SECURE_SSL_REDIRECT=False,
    ALLOWED_HOSTS=["testserver"],
    STRIPE_SECRET_KEY="sk_test_x",
    STRIPE_WEBHOOK_SECRET="whsec_test_x",
    PLAN_BY_SLUG=PLAN_PRICES,
    STRIPE_PLAN_PRICES={v: k for k, v in PLAN_PRICES.items()},
    STORAGES={
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        }
    },
)


def make_subscription(user, status, plan="starter", sub_id="sub_1", **kwargs):
    return Subscription.objects.create(
        user=user,
        stripe_subscription_id=sub_id,
        stripe_price_id=PLAN_PRICES.get(plan, ""),
        plan=plan,
        status=status,
        **kwargs,
    )


@TEST_SETTINGS
class PricingPageTests(TestCase):
    def test_pricing_page_renders_three_plans(self):
        response = Client().get(reverse("billing:pricing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Starter")
        self.assertContains(response, "Growth")
        self.assertContains(response, "Scale")
        self.assertContains(response, "Best Value")

    def test_checkout_requires_login(self):
        response = Client().post(reverse("billing:checkout", args=["starter"]))
        self.assertEqual(response.status_code, 302)

    def test_checkout_unconfigured_redirects_to_pricing(self):
        user = User.objects.create_user("buyer", email="b@example.com", password="x")
        client = Client()
        client.force_login(user)
        with override_settings(STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET=""):
            response = client.post(reverse("billing:checkout", args=["starter"]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("pricing", response.url)

    def test_checkout_unknown_plan_rejected(self):
        user = User.objects.create_user("buyer2", email="b2@example.com", password="x")
        client = Client()
        client.force_login(user)
        response = client.post(reverse("billing:checkout", args=["notaplan"]))
        self.assertEqual(response.status_code, 400)

    def test_checkout_is_subscription_mode_only(self):
        user = User.objects.create_user("buyer3", email="b3@example.com", password="x")
        client = Client()
        client.force_login(user)
        with patch("billing.views.stripe_gateway.create_checkout", return_value="https://checkout.test") as create:
            response = client.post(reverse("billing:checkout", args=["starter"]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "https://checkout.test")
        create.assert_called_once()
        self.assertEqual(create.call_args.kwargs["price_id"], "price_starter")

    def test_no_one_off_payment_code_path(self):
        import inspect

        from .services import stripe_gateway

        for name, fn in inspect.getmembers(stripe_gateway, inspect.isfunction):
            self.assertNotIn("payment", inspect.getsource(fn).replace('"payment"', ""), name)
        self.assertFalse(hasattr(stripe_gateway, "create_payment"))


@TEST_SETTINGS
class EntitlementTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", email="u@example.com", password="x")

    def test_statuses_granting_access(self):
        for status in ("active", "trialing", "past_due"):
            Subscription.objects.all().delete()
            make_subscription(self.user, status, sub_id=f"sub_{status}")
            self.assertTrue(self.user.has_active_subscription(), status)
            self.assertEqual(self.user.current_plan(), "starter")

    def test_statuses_without_access(self):
        for status in ("canceled", "unpaid", "incomplete", "incomplete_expired", "paused"):
            Subscription.objects.all().delete()
            make_subscription(self.user, status, sub_id=f"sub_{status}")
            self.assertFalse(self.user.has_active_subscription(), status)
            self.assertEqual(self.user.current_plan(), "")

    def test_unknown_plan_grants_no_access(self):
        make_subscription(self.user, "active", plan="", sub_id="sub_unknown")
        self.assertFalse(self.user.has_active_subscription())

    def test_cancel_at_period_end_still_active_until_period_end(self):
        sub = make_subscription(self.user, "active", sub_id="sub_c", cancel_at_period_end=True)
        self.assertTrue(self.user.has_active_subscription())
        sub.status = Subscription.Status.CANCELED
        sub.save()
        self.assertFalse(self.user.has_active_subscription())

    def test_payment_failed_flag(self):
        make_subscription(self.user, "past_due", sub_id="sub_pd")
        self.assertTrue(self.user.has_active_subscription())
        from .entitlements import payment_failed

        self.assertTrue(payment_failed(self.user))

    def test_anonymous_user_has_no_access(self):
        from django.contrib.auth.models import AnonymousUser

        anon = AnonymousUser()
        self.assertFalse(anon.has_active_subscription() if hasattr(anon, "has_active_subscription") else False)


@TEST_SETTINGS
class StripeWebhookTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("web", email="w@example.com", password="x")

    def _post_event(self, event):
        payload = json.dumps(event).encode()
        with patch(
            "billing.views.stripe_gateway.verify_signature",
            return_value=event,
        ):
            return Client().post(
                reverse("billing:stripe_webhook"),
                data=payload,
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="t=1,v1=test",
            )

    def _event(self, event_id, event_type, obj, created=1000):
        return {
            "id": event_id,
            "type": event_type,
            "created": created,
            "data": {"object": obj},
        }

    def _remote_sub(self, *, status="active", price_id="price_starter", created_period=2000):
        return {
            "id": "sub_1",
            "customer": "cus_1",
            "status": status,
            "cancel_at_period_end": False,
            "current_period_end": created_period,
            "metadata": {"user_id": str(self.user.pk), "plan": "starter"},
            "items": {"data": [{"price": {"id": price_id}}]},
        }

    def test_bad_signature_rejected(self):
        response = Client().post(
            reverse("billing:stripe_webhook"),
            data="{}",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="t=1,v1=deadbeef",
        )
        self.assertEqual(response.status_code, 400)

    def test_subscription_created_upserts_and_links_customer(self):
        event = self._event(
            "evt_1",
            "customer.subscription.created",
            {"id": "sub_1", "metadata": {"user_id": str(self.user.pk)}},
        )
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(),
        ):
            response = self._post_event(event)
        self.assertEqual(response.status_code, 200)
        sub = Subscription.objects.get(stripe_subscription_id="sub_1")
        self.assertEqual(sub.user, self.user)
        self.assertEqual(sub.plan, "starter")
        self.assertEqual(sub.status, "active")
        self.assertTrue(StripeCustomer.objects.filter(user=self.user, stripe_customer_id="cus_1").exists())
        self.assertTrue(WebhookEvent.objects.get(stripe_event_id="evt_1").processed)

    def test_replay_is_dropped(self):
        event = self._event(
            "evt_replay",
            "customer.subscription.updated",
            {"id": "sub_1", "metadata": {"user_id": str(self.user.pk)}},
        )
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(),
        ) as retrieve:
            self.assertEqual(self._post_event(event).status_code, 200)
            self.assertEqual(self._post_event(event).status_code, 200)
        self.assertEqual(retrieve.call_count, 1)
        self.assertEqual(WebhookEvent.objects.filter(stripe_event_id="evt_replay").count(), 1)
        self.assertEqual(Subscription.objects.count(), 1)

    def test_out_of_order_event_is_ignored(self):
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(status="active"),
        ):
            self._post_event(
                self._event(
                    "evt_new",
                    "customer.subscription.updated",
                    {"id": "sub_1", "metadata": {"user_id": str(self.user.pk)}},
                    created=2000,
                )
            )
        # An older event claiming the subscription was canceled arrives late.
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(status="canceled"),
        ):
            self._post_event(
                self._event(
                    "evt_old",
                    "customer.subscription.updated",
                    {"id": "sub_1", "metadata": {"user_id": str(self.user.pk)}},
                    created=1000,
                )
            )
        sub = Subscription.objects.get(stripe_subscription_id="sub_1")
        self.assertEqual(sub.status, "active")

    def test_unknown_status_grants_no_access(self):
        event = self._event(
            "evt_weird",
            "customer.subscription.updated",
            {"id": "sub_1", "metadata": {"user_id": str(self.user.pk)}},
        )
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(status="mystery_status"),
        ):
            self.assertEqual(self._post_event(event).status_code, 200)
        sub = Subscription.objects.get(stripe_subscription_id="sub_1")
        self.assertEqual(sub.status, "canceled")
        self.assertFalse(self.user.has_active_subscription())

    def test_unknown_price_grants_no_access(self):
        event = self._event(
            "evt_price",
            "customer.subscription.updated",
            {"id": "sub_1", "metadata": {"user_id": str(self.user.pk)}},
        )
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(price_id="price_other"),
        ):
            self._post_event(event)
        sub = Subscription.objects.get(stripe_subscription_id="sub_1")
        self.assertEqual(sub.plan, "")
        self.assertFalse(self.user.has_active_subscription())

    def test_checkout_completed_links_user_and_subscription(self):
        event = self._event(
            "evt_checkout",
            "checkout.session.completed",
            {
                "mode": "subscription",
                "customer": "cus_9",
                "subscription": "sub_1",
                "metadata": {"user_id": str(self.user.pk), "plan": "growth"},
                "customer_details": {"email": self.user.email},
            },
        )
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(price_id="price_growth"),
        ):
            response = self._post_event(event)
        self.assertEqual(response.status_code, 200)
        sub = Subscription.objects.get(stripe_subscription_id="sub_1")
        self.assertEqual(sub.plan, "growth")
        self.assertTrue(StripeCustomer.objects.filter(stripe_customer_id="cus_9").exists())

    def test_checkout_completed_ignores_one_off_mode(self):
        event = self._event(
            "evt_mode",
            "checkout.session.completed",
            {
                "mode": "payment",
                "customer": "cus_x",
                "metadata": {"user_id": str(self.user.pk)},
            },
        )
        self.assertEqual(self._post_event(event).status_code, 200)
        self.assertEqual(Subscription.objects.count(), 0)

    def test_invoice_payment_failed_syncs_past_due(self):
        make_subscription(self.user, "active", sub_id="sub_1")
        event = self._event(
            "evt_inv",
            "invoice.payment_failed",
            {"subscription": "sub_1"},
        )
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(status="past_due"),
        ):
            self.assertEqual(self._post_event(event).status_code, 200)
        sub = Subscription.objects.get(stripe_subscription_id="sub_1")
        self.assertEqual(sub.status, "past_due")
        self.assertTrue(self.user.has_active_subscription())

    def test_handler_failure_returns_500_and_retries(self):
        event = self._event(
            "evt_fail",
            "customer.subscription.updated",
            {"id": "sub_1", "metadata": {"user_id": str(self.user.pk)}},
        )
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            side_effect=RuntimeError("stripe down"),
        ):
            self.assertEqual(self._post_event(event).status_code, 500)
        record = WebhookEvent.objects.get(stripe_event_id="evt_fail")
        self.assertFalse(record.processed)
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value=self._remote_sub(),
        ):
            self.assertEqual(self._post_event(event).status_code, 200)
        record.refresh_from_db()
        self.assertTrue(record.processed)
        self.assertEqual(Subscription.objects.count(), 1)

    def test_unresolvable_user_returns_200_without_writing(self):
        event = self._event(
            "evt_nouser",
            "customer.subscription.updated",
            {"id": "sub_1", "metadata": {"user_id": "999999"}},
        )
        with patch(
            "billing.views.stripe_gateway.retrieve_subscription",
            return_value={**self._remote_sub(), "metadata": {"user_id": "999999"}, "customer": "cus_none"},
        ):
            self.assertEqual(self._post_event(event).status_code, 200)
        self.assertEqual(Subscription.objects.count(), 0)


@TEST_SETTINGS
class PortalTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("p", email="p@example.com", password="x")
        self.client = Client()
        self.client.force_login(self.user)

    def test_portal_requires_customer(self):
        response = self.client.post(reverse("billing:portal"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("manage", response.url)

    def test_portal_redirects_to_stripe(self):
        StripeCustomer.objects.create(user=self.user, stripe_customer_id="cus_1")
        with patch(
            "billing.views.stripe_gateway.create_portal_session",
            return_value="https://billing.stripe.com/session",
        ) as create:
            response = self.client.post(reverse("billing:portal"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "https://billing.stripe.com/session")
        self.assertEqual(create.call_args.kwargs["customer_id"], "cus_1")

    def test_manage_page_shows_past_due_banner(self):
        make_subscription(self.user, "past_due", sub_id="sub_pd")
        response = self.client.get(reverse("billing:manage"))
        self.assertContains(response, "Your last payment failed")
