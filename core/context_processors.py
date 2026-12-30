"""Technical SEO for public pages: unique title/description, canonical, OG
tags; everything else noindex. Public pages are home, terms and privacy."""
from django.conf import settings

SITE_NAME = "DJ Boilerplate"

PUBLIC_PAGES = {
    "home": (
        "DJ Boilerplate — Django boilerplate for solo SaaS developers",
        "DJ Boilerplate is a Django SaaS starter with auth, Stripe subscriptions, Celery jobs, R2 uploads, tests and production checks already wired. Clone it and ship the product.",
    ),
    "terms": (
        f"Terms of Service — {SITE_NAME}",
        f"The terms that apply when you use {SITE_NAME}.",
    ),
    "privacy": (
        f"Privacy Policy — {SITE_NAME}",
        f"How {SITE_NAME} handles your personal data.",
    ),
    "resources": (
        f"Resources — {SITE_NAME}",
        f"Links worth bookmarking for solo Django developers: docs, billing, storage and queues.",
    ),
    "about": (
        f"About — {SITE_NAME}",
        f"Who made {SITE_NAME} and why a Django boilerplate for solo SaaS developers.",
    ),
}


def seo(request):
    match = getattr(request, "resolver_match", None)
    url_name = getattr(match, "url_name", "") or ""
    title, description = PUBLIC_PAGES.get(
        url_name,
        (SITE_NAME, "Django boilerplate for solo SaaS developers."),
    )
    path = request.path
    return {
        "seo_title": title,
        "seo_description": description,
        "seo_canonical": f"{settings.BASE_URL.rstrip('/')}{path}",
        "seo_public": url_name in PUBLIC_PAGES,
        "seo_site_name": SITE_NAME,
    }
