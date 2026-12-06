from django.urls import path

from dispatch import views

app_name = "dispatch"

urlpatterns = [
    path("", views.dispatch_board, name="list"),
    path("assign/", views.assign_order, name="assign"),
    path("unassign/", views.unassign_order, name="unassign"),
]
