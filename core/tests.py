from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from proj.settings_checks import validate_core_settings

TEST_SETTINGS = override_settings(
    SECURE_SSL_REDIRECT=False,
    ALLOWED_HOSTS=["testserver"],
    BASE_URL="https://example.com",
    STORAGES={
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        }
    },
)


def good_env(**overrides):
    env = {
        "SECRET_KEY": "a-real-secret-key-value",
        "ALLOWED_HOSTS": "example.com",
        "BASE_URL": "https://example.com",
        "DB_ENGINE": "postgres",
        "DB_NAME": "db",
        "DB_USER": "u",
        "DB_PASSWORD": "p",
        "DB_HOST": "db.internal",
        "REDIS_URL": "redis://redis.internal:6379/0",
        "R2_ACCESS_KEY_ID": "k",
        "R2_SECRET_ACCESS_KEY": "s",
        "R2_BUCKET_NAME": "b",
        "R2_ENDPOINT_URL": "https://acc.r2.cloudflarestorage.com",
        "STRIPE_SECRET_KEY": "sk",
        "STRIPE_WEBHOOK_SECRET": "whsec",
        "STRIPE_PRICE_STARTER": "p1",
        "STRIPE_PRICE_GROWTH": "p2",
        "STRIPE_PRICE_SCALE": "p3",
    }
    env.update(overrides)
    return env


@TEST_SETTINGS
class CoreSettingsValidationTests(TestCase):
    def test_good_env_passes(self):
        self.assertTrue(validate_core_settings(good_env()))

    def test_missing_redis_fails_with_name(self):
        env = good_env()
        env.pop("REDIS_URL")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_core_settings(env)
        self.assertIn("REDIS_URL", str(ctx.exception))

    def test_missing_r2_fails(self):
        env = good_env(R2_BUCKET_NAME="")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_core_settings(env)
        self.assertIn("R2_BUCKET_NAME", str(ctx.exception))

    def test_missing_stripe_fails(self):
        env = good_env(STRIPE_WEBHOOK_SECRET="", STRIPE_PRICE_SCALE="")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_core_settings(env)
        self.assertIn("STRIPE_WEBHOOK_SECRET", str(ctx.exception))
        self.assertIn("STRIPE_PRICE_SCALE", str(ctx.exception))

    def test_sqlite_in_production_fails(self):
        env = good_env(DB_ENGINE="sqlite")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_core_settings(env)
        self.assertIn("DB_ENGINE", str(ctx.exception))

    def test_dev_secret_key_fails(self):
        env = good_env(SECRET_KEY="django-insecure-local-dev-only-not-for-production")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_core_settings(env)
        self.assertIn("SECRET_KEY", str(ctx.exception))

    def test_localhost_only_allowed_hosts_fails(self):
        env = good_env(ALLOWED_HOSTS="localhost,127.0.0.1")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_core_settings(env)
        self.assertIn("ALLOWED_HOSTS", str(ctx.exception))

    def test_http_base_url_fails(self):
        env = good_env(BASE_URL="http://example.com")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_core_settings(env)
        self.assertIn("BASE_URL", str(ctx.exception))


@TEST_SETTINGS
class SeoTests(TestCase):
    def setUp(self):
        cache.clear()
        from unittest.mock import patch
        self._stars = patch("core.social.get_github_stars", return_value=119)
        self._stars.start()
        self.addCleanup(self._stars.stop)
        self.user = User.objects.create_user("u", email="u@example.com", password="x")

    def test_public_pages_have_unique_titles_and_meta(self):
        titles = set()
        descriptions = set()
        for name in ("home", "terms", "privacy"):
            response = Client().get(reverse(name))
            self.assertEqual(response.status_code, 200)
            html = response.content.decode()
            self.assertIn('name="robots" content="index, follow"', html)
            self.assertIn('rel="canonical"', html)
            self.assertIn('property="og:title"', html)
            self.assertIn("<h1", html.lower())
            titles.add(response.context["seo_title"])
            descriptions.add(response.context["seo_description"])
        self.assertEqual(len(titles), 3)
        self.assertEqual(len(descriptions), 3)

    def test_resources_and_about_pages(self):
        for name in ("resources", "about"):
            response = Client().get(reverse(name))
            self.assertEqual(response.status_code, 200, name)
            self.assertIn(b'name="robots" content="index, follow"', response.content, name)
            self.assertIn(b"<h1", response.content, name)

    def test_sitemap_lists_public_pages(self):
        response = Client().get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("https://example.com/", body)
        self.assertIn("https://example.com/terms/", body)
        self.assertIn("https://example.com/privacy/", body)
        self.assertIn("https://example.com/resources/", body)
        self.assertIn("https://example.com/about/", body)
        self.assertNotIn("/dashboard/", body)

    def test_robots_txt(self):
        response = Client().get("/robots.txt")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("Disallow: /admin/", body)
        self.assertIn("Disallow: /accounts/", body)
        self.assertIn("Sitemap: https://example.com/sitemap.xml", body)

    def test_ai_prompt_page_is_noindex(self):
        response = Client().get(reverse("ai_prompt"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Read AGENTS.md")
        self.assertIn(b'name="robots" content="noindex, nofollow"', response.content)

    def test_app_pages_are_noindex(self):
        client = Client()
        client.force_login(self.user)
        response = client.get(reverse("dashboard"))
        self.assertIn(b'name="robots" content="noindex, nofollow"', response.content)


@TEST_SETTINGS
class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    @override_settings(RATE_LIMIT_PUBLIC="2/m")
    def test_public_page_rate_limit(self):
        client = Client()
        self.assertEqual(client.get(reverse("home")).status_code, 200)
        self.assertEqual(client.get(reverse("home")).status_code, 200)
        self.assertEqual(client.get(reverse("home")).status_code, 429)

    @override_settings(RATE_LIMIT_AUTH="2/m")
    def test_oauth_login_rate_limit(self):
        client = Client()
        url = "/accounts/login/"
        self.assertEqual(client.get(url).status_code, 200)
        self.assertEqual(client.get(url).status_code, 200)
        self.assertEqual(client.get(url).status_code, 429)


@TEST_SETTINGS
class SocialProofTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_get_github_stars_fetches_and_caches(self):
        from unittest.mock import Mock, patch
        from core.social import get_github_stars

        response = Mock()
        response.json.return_value = {"stargazers_count": 123}
        with patch("core.social.requests.get", return_value=response) as get:
            self.assertEqual(get_github_stars(), 123)
            self.assertEqual(get_github_stars(), 123)
        self.assertEqual(get.call_count, 1)

    def test_get_github_stars_failure_returns_none(self):
        from unittest.mock import patch
        import requests
        from core.social import get_github_stars

        with patch("core.social.requests.get", side_effect=requests.RequestException("down")):
            self.assertIsNone(get_github_stars())

    def test_home_shows_stars_repo_and_reddit(self):
        from unittest.mock import patch

        with patch("core.social.get_github_stars", return_value=119):
            html = Client().get(reverse("home")).content.decode()
        self.assertIn("119", html)
        self.assertIn("stars on GitHub", html)
        self.assertIn("github.com/cangeorgecode/Django_Boilerplate_Free", html)
        self.assertIn("reddit.com/r/django/comments/1j9jyc4", html)

    def test_home_omits_number_when_stars_unavailable(self):
        from unittest.mock import patch

        with patch("core.social.get_github_stars", return_value=None):
            html = Client().get(reverse("home")).content.decode()
        self.assertNotIn("stars on GitHub", html)
        self.assertIn("Star it on GitHub", html)


@TEST_SETTINGS
class AppShellAndThemeTests(TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.user = User.objects.create_user("shell", email="shell@example.com", password="x")
        self.client = Client()
        self.client.force_login(self.user)
        self._stars = patch("core.social.get_github_stars", return_value=1)
        self._stars.start()
        self.addCleanup(self._stars.stop)

    def test_theme_toggle_and_init_script_on_public_pages(self):
        html = Client().get(reverse("home")).content.decode()
        self.assertIn('data-theme="atelier"', html)
        self.assertIn("localStorage.getItem('djbp-theme')", html)
        self.assertIn("data-theme-toggle", html)
        self.assertIn("atelier-dark", html)

    def test_app_pages_use_sidebar_shell(self):
        for url in (reverse("dashboard"), reverse("jobs:list"), reverse("uploads:upload"), reverse("billing:manage"), reverse("profile")):
            html = self.client.get(url).content.decode()
            self.assertIn('id="app-drawer"', html, url)
            self.assertIn("drawer-side", html, url)
            self.assertIn("data-theme-toggle", html, url)

    def test_dashboard_shows_account_counts(self):
        from jobs.models import Job
        Job.objects.create(user=self.user)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.context["jobs_count"], 1)
        self.assertContains(response, "Welcome back, shell@example.com")

    def test_forms_use_daisyui_widget_classes(self):
        response = self.client.get(reverse("jobs:create"))
        self.assertContains(response, 'class="select w-full"')
        self.assertContains(response, 'hx-post="')
        self.assertContains(response, "hx-disabled-elt")
        self.assertContains(response, "htmx-indicator")
