"""Health check: exit non-zero when Redis (the Celery broker) is unreachable."""
import sys

import redis
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Ping Redis and exit non-zero if it is unreachable."

    def handle(self, *args, **options):
        url = getattr(settings, "REDIS_URL", "")
        if not url:
            self.stderr.write("REDIS_URL is not set.")
            sys.exit(1)
        try:
            client = redis.Redis.from_url(url, socket_connect_timeout=3, socket_timeout=3)
            client.ping()
        except Exception as exc:
            self.stderr.write(f"Redis unreachable: {exc}")
            sys.exit(1)
        self.stdout.write("Redis OK")
