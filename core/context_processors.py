"""Technical SEO for public pages: unique title/description, canonical, OG
tags; everything else noindex. Public pages are home, terms and privacy."""
from django.conf import settings

PUBLIC_PAGES = {
    "home": (
        "Your SaaS Name — Simple software for your work",
        "Your SaaS Name helps you get the job done with simple, reliable software.",
    ),
    "terms": (
        "Terms of Service — Your SaaS Name",
        "The terms that apply when you use Your SaaS Name.",
    ),
    "privacy": (
        "Privacy Policy — Your SaaS Name",
        "How Your SaaS Name handles your personal data.",
    ),
}


def seo(request):
    match = getattr(request, "resolver_match", None)
    url_name = getattr(match, "url_name", "") or ""
    title, description = PUBLIC_PAGES.get(
        url_name,
        ("Your SaaS Name", "Simple software for your work."),
    )
    path = request.path
    return {
        "seo_title": title,
        "seo_description": description,
        "seo_canonical": f"{settings.BASE_URL.rstrip('/')}{path}",
        "seo_public": url_name in PUBLIC_PAGES,
        "seo_site_name": "Your SaaS Name",
    }
