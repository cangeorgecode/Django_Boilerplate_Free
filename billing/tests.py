import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from . import tiers
from .models import Subscription

TEST_SETTINGS = override_settings(
    SECURE_SSL_REDIRECT=False,
    ALLOWED_HOSTS=["testserver"],
    STRIPE_SECRET_KEY="",
    STRIPE_WEBHOOK_SECRET="",
    STORAGES={
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        }
    },
)


@TEST_SETTINGS
class PricingPageTests(TestCase):
    def test_pricing_page_renders(self):
        response = Client().get(reverse("billing:pricing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Starter")
        self.assertContains(response, "Best Value")

    def test_checkout_requires_login(self):
        response = Client().post(reverse("billing:checkout", args=["starter"]))
        self.assertEqual(response.status_code, 302)

    def test_checkout_unconfigured_redirects_to_pricing(self):
        user = User.objects.create_user("buyer", email="b@example.com", password="x")
        client = Client()
        client.force_login(user)
        response = client.post(reverse("billing:checkout", args=["starter"]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("pricing", response.url)

    def test_checkout_unknown_plan_rejected(self):
        user = User.objects.create_user("buyer2", email="b2@example.com", password="x")
        client = Client()
        client.force_login(user)
        response = client.post(reverse("billing:checkout", args=["notaplan"]))
        self.assertEqual(response.status_code, 400)

    def test_checkout_uses_subscription_mode(self):
        user = User.objects.create_user("buyer3", email="b3@example.com", password="x")
        client = Client()
        client.force_login(user)
        with patch.object(tiers, "stripe_price_id", return_value="price_starter"), \
             patch("billing.views.stripe_gateway.create_checkout", return_value="https://checkout.test") as create:
            response = client.post(reverse("billing:checkout", args=["starter"]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "https://checkout.test")
        create.assert_called_once()
        self.assertEqual(create.call_args.kwargs["plan_slug"], "starter")


@TEST_SETTINGS
class WebhookRejectionTests(TestCase):
    def test_stripe_webhook_rejects_bad_signature(self):
        response = Client().post(
            reverse("billing:stripe_webhook"),
            data="{}",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="t=1,v1=deadbeef",
        )
        self.assertEqual(response.status_code, 400)

    def test_plan_by_price_id_unknown_returns_empty(self):
        self.assertEqual(tiers.plan_by_price_id("price_unknown"), "")
