from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .forms import JobCreateForm
from .models import Job
from .tasks import process_upload


@login_required
def create(request):
    form = JobCreateForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        job = Job.objects.create(
            user=request.user,
            input_file=form.cleaned_data.get("input_file"),
        )
        process_upload.delay(job.pk)
        messages.success(request, "Your job is queued.")
        return redirect("jobs:detail", job_id=job.pk)
    return render(request, "jobs/create.html", {"form": form})


@login_required
def list_jobs(request):
    jobs = request.user.jobs.order_by("-created_at")[:30]
    return render(request, "jobs/list.html", {"jobs": jobs})


@login_required
def detail(request, job_id):
    job = get_object_or_404(Job, pk=job_id, user=request.user)
    return render(request, "jobs/detail.html", {"job": job})
