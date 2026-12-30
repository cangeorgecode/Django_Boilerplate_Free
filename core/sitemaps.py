from urllib.parse import urlparse

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.contrib.sites.models import Site
from django.urls import reverse


class PublicPagesSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def get_urls(self, page=1, site=None, protocol=None):
        parsed = urlparse(settings.BASE_URL)
        site = Site(domain=parsed.netloc, name=parsed.netloc)
        return super().get_urls(page=page, site=site, protocol=parsed.scheme)

    def items(self):
        return ["home", "terms", "privacy", "resources", "about"]

    def location(self, item):
        return reverse(item)
