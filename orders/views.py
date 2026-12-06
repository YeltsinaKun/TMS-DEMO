from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from dispatch.models import OrderTripAllocation
from orders.models import Order

LATE_WARNING_HOURS = 4  # Mặc định chờ xác nhận với nghiệp vụ.
PAGE_SIZES = (10, 20)
SAVED_VIEWS = (
    ("all", "Tất cả"),
    ("unassigned", "Chưa gán chuyến"),
    ("in_transit", "Đang vận chuyển"),
    ("late", "Giao trễ"),
)
SORT_FIELDS = {
    "delivery": "requested_delivery_at",
    "code": "order_code",
    "revenue": "revenue_vnd",
}


def _view_queryset(queryset, view_name, now):
    if view_name == "unassigned":
        return queryset.filter(status=Order.Status.CONFIRMED, trip__isnull=True)
    if view_name == "in_transit":
        return queryset.filter(status=Order.Status.IN_TRANSIT)
    if view_name == "late":
        return queryset.filter(
            requested_delivery_at__lt=now,
        ).exclude(status__in=(Order.Status.DELIVERED, Order.Status.CANCELLED))
    return queryset


def _query_url(request, **changes):
    params = request.GET.copy()
    for key, value in changes.items():
        if value is None:
            params.pop(key, None)
        else:
            params[key] = str(value)
    query = params.urlencode()
    base_url = reverse("orders:list")
    return f"{base_url}?{query}" if query else base_url


def _format_integer(value):
    return f"{value:,}".replace(",", ".")


def _format_volume(value):
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


@require_GET
@login_required
def order_list(request):
    now = timezone.localtime()
    warning_until = now + timedelta(hours=LATE_WARNING_HOURS)
    view_name = request.GET.get("view", "all")
    if view_name not in dict(SAVED_VIEWS):
        view_name = "all"

    status = request.GET.get("status", "")
    valid_statuses = {value for value, _label in Order.Status.choices}
    if status not in valid_statuses:
        status = ""

    query = request.GET.get("q", "").strip()
    queryset = Order.objects.select_related(
        "customer", "pickup_location", "delivery_location"
    ).annotate(has_allocations=Exists(OrderTripAllocation.objects.filter(order_id=OuterRef("pk"))))
    if query:
        queryset = queryset.filter(
            Q(order_code__icontains=query)
            | Q(customer__name__icontains=query)
            | Q(pickup_location__name__icontains=query)
            | Q(delivery_location__name__icontains=query)
        )
    if status:
        queryset = queryset.filter(status=status)

    view_counts = {
        name: _view_queryset(queryset, name, now).count() for name, _label in SAVED_VIEWS
    }
    filtered_orders = _view_queryset(queryset, view_name, now)
    total_count = view_counts[view_name]

    per_page = request.GET.get("per", "10")
    try:
        per_page = int(per_page)
    except (TypeError, ValueError):
        per_page = 10
    if per_page not in PAGE_SIZES:
        per_page = 10

    sort = request.GET.get("sort", "delivery")
    if sort not in SORT_FIELDS:
        sort = "delivery"

    paginator = Paginator(filtered_orders.order_by(SORT_FIELDS[sort], "pk"), per_page)
    try:
        page_obj = paginator.page(request.GET.get("page", 1))
    except (EmptyPage, PageNotAnInteger):
        page_obj = paginator.page(1)

    for order in page_obj.object_list:
        order.weight_display = _format_integer(order.weight_kg)
        order.volume_display = _format_volume(order.volume_m3)
        order.revenue_display = f"{_format_integer(order.revenue_vnd)} đ"
        order.delivery_label = ""
        if order.status == Order.Status.DELIVERED:
            if order.actual_delivery_at and order.actual_delivery_at > order.requested_delivery_at:
                order.delivery_label = "Giao trễ"
                order.delivery_label_class = "text-rose-700 bg-rose-50"
        elif order.status != Order.Status.CANCELLED:
            if order.requested_delivery_at < now:
                order.delivery_label = "Trễ"
                order.delivery_label_class = "text-rose-700 bg-rose-50"
            elif order.requested_delivery_at <= warning_until:
                order.delivery_label = "Sắp trễ"
                order.delivery_label_class = "text-amber-800 bg-amber-50"

        order.status_class = {
            Order.Status.DRAFT: "bg-slate-100 text-slate-700",
            Order.Status.CONFIRMED: "bg-cyan-50 text-cyan-800",
            Order.Status.ASSIGNED: "bg-violet-50 text-violet-800",
            Order.Status.IN_TRANSIT: "bg-blue-50 text-blue-800",
            Order.Status.DELIVERED: "bg-emerald-50 text-emerald-800",
            Order.Status.CANCELLED: "bg-slate-200 text-slate-600",
        }[order.status]

    page_number = page_obj.number
    page_start = (page_number - 1) * per_page + 1 if total_count else 0
    page_end = min(page_number * per_page, total_count)
    view_tabs = [
        {
            "key": name,
            "label": label,
            "count": view_counts[name],
            "active": name == view_name,
            "url": _query_url(request, view=name, page=None),
        }
        for name, label in SAVED_VIEWS
    ]

    selected_order = None
    selected_id = request.GET.get("selected", "")
    if selected_id.isdigit():
        selected_order = get_object_or_404(
            Order.objects.select_related("customer", "pickup_location", "delivery_location"),
            pk=int(selected_id),
        )
        selected_order.revenue_display = f"{_format_integer(selected_order.revenue_vnd)} đ"
        selected_order.status_class = {
            Order.Status.DRAFT: "bg-slate-100 text-slate-700",
            Order.Status.CONFIRMED: "bg-cyan-50 text-cyan-800",
            Order.Status.ASSIGNED: "bg-violet-50 text-violet-800",
            Order.Status.IN_TRANSIT: "bg-blue-50 text-blue-800",
            Order.Status.DELIVERED: "bg-emerald-50 text-emerald-800",
            Order.Status.CANCELLED: "bg-slate-200 text-slate-600",
        }[selected_order.status]

    context = {
        "orders_page": page_obj,
        "view_tabs": view_tabs,
        "view_name": view_name,
        "view_counts": view_counts,
        "query": query,
        "status": status,
        "status_choices": Order.Status.choices,
        "per_page": per_page,
        "page_sizes": PAGE_SIZES,
        "sort": sort,
        "sort_urls": {name: _query_url(request, sort=name, page=None) for name in SORT_FIELDS},
        "total_count": total_count,
        "page_start": page_start,
        "page_end": page_end,
        "previous_url": _query_url(request, page=page_number - 1)
        if page_obj.has_previous()
        else "",
        "next_url": _query_url(request, page=page_number + 1) if page_obj.has_next() else "",
        "selected_order": selected_order,
        "selected_close_url": _query_url(request, selected=None),
    }
    template = (
        "orders/partials/panel.html"
        if request.headers.get("HX-Request") == "true"
        else "orders/list.html"
    )
    return render(request, template, context)
