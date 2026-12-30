from django.urls import path

from . import views

urlpatterns = [
    path('', views.HomeView.as_view(), name='home'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('terms/', views.terms, name='terms'),
    path('privacy/', views.privacy, name='privacy'),
    path('ai-prompt/', views.ai_prompt, name='ai_prompt'),
    path('robots.txt', views.robots_txt, name='robots_txt'),
]
