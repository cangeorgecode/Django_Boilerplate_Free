import os

from celery import Celery
from celery.signals import task_failure

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "proj.settings")

app = Celery("proj")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@task_failure.connect
def log_task_failure(sender=None, task_id=None, exception=None, args=None, kwargs=None, **extra):
    """Log task failures with the task name and ids only — never secrets or
    user file contents."""
    import logging

    safe_args = [a if isinstance(a, int) else type(a).__name__ for a in (args or ())]
    logging.getLogger("celery").error(
        "task failed name=%s id=%s args=%s error=%s",
        getattr(sender, "name", "unknown"),
        task_id,
        safe_args,
        exception,
    )
