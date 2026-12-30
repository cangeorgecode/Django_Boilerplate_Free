"""Social proof data: live GitHub star count (cached), plus the original
Reddit launch thread. Star count comes from the GitHub API; when the API is
rate-limited or unreachable the template just omits the number."""
import logging

import requests
from django.core.cache import cache

logger = logging.getLogger(__name__)

GITHUB_REPO = "cangeorgecode/Django_Boilerplate_Free"
REPO_URL = f"https://github.com/{GITHUB_REPO}"
REDDIT_URL = (
    "https://www.reddit.com/r/django/comments/1j9jyc4/"
    "13_months_into_django_built_a_boilerplate_to_share/"
)
REDDIT_TITLE = "13 months into Django, built a boilerplate to share"

_STARS_CACHE_KEY = "social:github_stars:" + GITHUB_REPO
_STARS_CACHE_TTL = 600  # 10 minutes
_API_TIMEOUT = 3


def get_github_stars():
    """Return the repo's star count, or None if it cannot be fetched."""
    cached = cache.get(_STARS_CACHE_KEY)
    if cached is not None:
        return cached
    try:
        response = requests.get(
            f"https://api.github.com/repos/{GITHUB_REPO}",
            headers={"Accept": "application/vnd.github+json"},
            timeout=_API_TIMEOUT,
        )
        response.raise_for_status()
        stars = int(response.json().get("stargazers_count", 0))
    except (requests.RequestException, ValueError, TypeError):
        logger.warning("could not fetch GitHub stars for %s", GITHUB_REPO)
        return None
    cache.set(_STARS_CACHE_KEY, stars, _STARS_CACHE_TTL)
    return stars
