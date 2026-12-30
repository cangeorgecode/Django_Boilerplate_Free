from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.views import View


class HomeView(View):
    template_name = 'core/home.html'

    def get(self, request):
        from billing import tiers

        from .social import REDDIT_TITLE, REDDIT_URL, REPO_URL, get_github_stars

        plan_cards = [
            {**tier, "configured": tiers.plan_configured(tier["slug"])}
            for tier in tiers.TIERS
        ]
        return render(
            request,
            self.template_name,
            {
                "plan_cards": plan_cards,
                "billing_configured": tiers.stripe_configured(),
                "repo_url": REPO_URL,
                "reddit_url": REDDIT_URL,
                "reddit_title": REDDIT_TITLE,
                "github_stars": get_github_stars(),
            },
        )


@login_required
def dashboard(request):
    from jobs.models import Job
    from uploads.models import UploadedFile

    jobs = Job.objects.filter(user=request.user)
    return render(request, 'core/dashboard.html', {
        'has_plan': request.user.has_active_subscription(),
        'plan': request.user.current_plan(),
        'files_count': UploadedFile.objects.filter(user=request.user).count(),
        'ready_files_count': UploadedFile.objects.filter(
            user=request.user, status=UploadedFile.Status.READY
        ).count(),
        'jobs_count': jobs.count(),
        'active_jobs_count': jobs.filter(status__in=[Job.Status.QUEUED, Job.Status.RUNNING]).count(),
    })


def terms(request):
    return render(request, 'core/terms.html')


def privacy(request):
    return render(request, 'core/privacy.html')


def resources(request):
    return render(request, 'core/resources.html')


def about(request):
    return render(request, 'core/about.html')


def ai_prompt(request):
    return render(request, 'core/ai_prompt.html')


def robots_txt(request):
    base = settings.BASE_URL.rstrip("/")
    lines = [
        "User-agent: *",
        "Allow: /",
        "Allow: /terms/",
        "Allow: /privacy/",
        "Disallow: /accounts/",
        "Disallow: /admin/",
        "Disallow: /billing/",
        "Disallow: /uploads/",
        "Disallow: /jobs/",
        f"Sitemap: {base}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")
