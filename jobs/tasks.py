"""One generic example task demonstrating the pattern: bounded retries with
exponential backoff, acks_late, time limits (settings-level), idempotent."""
import logging

from celery import shared_task

from .models import Job

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    max_retries=3,
    acks_late=True,
    default_retry_delay=60,
)
def process_upload(self, job_id):
    """Mark a job running, do the work, mark it done. Safe to run twice:
    a job already DONE is left untouched."""
    job = Job.objects.filter(pk=job_id).first()
    if job is None:
        logger.warning("process_upload: job %s does not exist", job_id)
        return
    if job.status == Job.Status.DONE:
        return

    job.status = Job.Status.RUNNING
    job.error = ""
    job.save(update_fields=["status", "error", "updated_at"])

    try:
        # Example work: replace with your real processing (file handling,
        # external API calls, etc). Keep it idempotent.
        _do_work(job)
    except Exception as exc:
        # Retry with exponential backoff; on final failure mark FAILED and log.
        retries = self.request.retries
        if retries < self.max_retries:
            logger.warning(
                "process_upload retrying job=%s attempt=%s error=%s",
                job_id, retries + 1, exc,
            )
            raise self.retry(exc=exc, countdown=2 ** retries)

        job.refresh_from_db(fields=["status"])
        job.status = Job.Status.FAILED
        job.error = str(exc)[:500]
        job.save(update_fields=["status", "error", "updated_at"])
        logger.error("process_upload failed job=%s error=%s", job_id, exc)
        return

    job.refresh_from_db(fields=["status"])
    if job.status != Job.Status.DONE:
        job.status = Job.Status.DONE
        job.save(update_fields=["status", "updated_at"])


def _do_work(job):
    """Placeholder work. Override or replace for your app."""
    return None
