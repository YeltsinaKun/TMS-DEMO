from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def shipment_import(request):
    return render(request, "documents/placeholder.html", {"page_title": "Import"})


@login_required
def shipment_statement(request):
    return render(request, "documents/placeholder.html", {"page_title": "Statement"})
