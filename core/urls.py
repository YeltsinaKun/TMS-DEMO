from django.urls import path

from core import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("dashboard/activity/", views.dashboard_activity, name="dashboard_activity"),
]
