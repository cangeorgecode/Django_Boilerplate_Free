from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .forms import JobCreateForm
from .models import Job
from .tasks import process_upload

PAGE_SIZE = 10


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
        if request.htmx:
            response = HttpResponse(status=204)
            response["HX-Redirect"] = reverse("jobs:detail", args=[job.pk])
            return response
        return redirect("jobs:detail", job_id=job.pk)
    if request.method == "POST" and request.htmx:
        # Return the form fragment with inline errors; HTMX swaps it in place.
        return render(request, "jobs/partials/_create_form.html", {"form": form})
    return render(request, "jobs/create.html", {"form": form})


@login_required
def list_jobs(request):
    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip()
    jobs = request.user.jobs.select_related("input_file").order_by("-created_at")

    if q:
        lookup = Q(input_file__original_filename__icontains=q) | Q(error__icontains=q)
        if q.isdigit():
            lookup |= Q(pk=int(q))
        jobs = jobs.filter(lookup)
    if status in Job.Status.values:
        jobs = jobs.filter(status=status)

    paginator = Paginator(jobs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "page_obj": page_obj,
        "jobs": page_obj.object_list,
        "q": q,
        "status": status,
        "status_choices": Job.Status.choices,
        "total_count": paginator.count,
    }
    if request.headers.get("HX-Target") == "jobs-results":
        # HTMX search/filter/pagination swaps only the results table.
        return render(request, "jobs/partials/_results.html", context)
    return render(request, "jobs/list.html", context)


@login_required
def detail(request, job_id):
    job = get_object_or_404(Job, pk=job_id, user=request.user)
    return render(request, "jobs/detail.html", {"job": job})
