from celery import shared_task

from .models import Job
from . import pipeline


@shared_task(bind=True, max_retries=0)
def process_job(self, job_id):
    job = Job.objects.get(pk=job_id)
    pipeline.run_pipeline(job)
