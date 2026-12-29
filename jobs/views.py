from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from .forms import JobCreateForm
from .models import Job
from .tasks import process_job


@login_required
def create(request):
    form = JobCreateForm(request.POST or None, user=request.user)

    if request.method == "POST" and form.is_valid():
        job = Job.objects.create(
            user=request.user,
            script=form.cleaned_data["script"],
            footage=form.cleaned_data.get("footage"),
        )
        process_job.delay(job.pk)
        messages.success(request, "Your video is queued — we'll get to work.")
        return redirect("jobs:detail", job_id=job.pk)

    context = {
        "form": form,
        "has_validated_footage": request.user.media_assets.filter(
            status="validated"
        ).exists(),
    }
    return render(request, "jobs/create.html", context)


@login_required
def list_jobs(request):
    jobs = request.user.jobs.order_by("-created_at")[:30]
    return render(request, "jobs/list.html", {"jobs": jobs})


@login_required
def detail(request, job_id):
    job = get_object_or_404(Job, pk=job_id, user=request.user)
    return render(request, "jobs/detail.html", {"job": job})


@login_required
def progress(request, job_id):
    job = get_object_or_404(Job, pk=job_id, user=request.user)
    return JsonResponse(
        {
            "status": job.status,
            "progress": job.progress,
            "error": job.error,
            "logs": (job.logs or [])[-20:],
            "output_id": job.output_id,
        }
    )
