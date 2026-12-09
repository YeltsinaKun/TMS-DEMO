from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from dispatch.models import OrderTripAllocation, Trip
from dispatch.services.profit import (
    calculate_trip_profits,
    format_vnd,
    summarize_trip_profits,
)
from orders.models import Order

BUSINESS_TIME_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
UNASSIGN_BLOCKED_STATUSES = {
    Order.Status.IN_TRANSIT,
    Order.Status.DELIVERED,
    Order.Status.CANCELLED,
}
TRIP_ASSIGNMENT_BLOCKED_STATUSES = {
    Trip.Status.CLOSED,
    Trip.Status.CANCELLED,
    Trip.Status.COMPLETED,
}
STATUS_CLASSES = {
    Trip.Status.PLANNED: "bg-slate-100 text-slate-700",
    Trip.Status.IN_PROGRESS: "bg-blue-50 text-blue-800",
    Trip.Status.COMPLETED: "bg-emerald-50 text-emerald-800",
    Trip.Status.CLOSED: "bg-violet-50 text-violet-800",
    Trip.Status.CANCELLED: "bg-rose-50 text-rose-800",
}


def _format_kg(value):
    return f"{value:,}".replace(",", ".")


def _request_date(request):
    raw_date = request.POST.get("date") if request.method == "POST" else request.GET.get("date")
    try:
        return (
            date.fromisoformat(raw_date)
            if raw_date
            else timezone.localtime(timezone=BUSINESS_TIME_ZONE).date()
        )
    except ValueError:
        return timezone.localtime(timezone=BUSINESS_TIME_ZONE).date()


def _request_trip_id(request):
    value = request.POST.get("trip") if request.method == "POST" else request.GET.get("trip")
    return int(value) if value and value.isdigit() else None


def _trip_load(trip_id):
    direct_load = Order.objects.filter(trip_id=trip_id).aggregate(total=Sum("weight_kg"))["total"]
    allocated_load = OrderTripAllocation.objects.filter(trip_id=trip_id).aggregate(
        total=Sum("weight_kg")
    )["total"]
    return (direct_load or 0) + (allocated_load or 0)


def _assignment_error(order, trip, loaded_weight=None):
    if order.status != Order.Status.CONFIRMED or order.trip_id is not None:
        return "Đơn không ở trạng thái chờ điều phối"
    if trip.status in TRIP_ASSIGNMENT_BLOCKED_STATUSES:
        return "Chuyến đã đóng hoặc đã hủy"

    current_load = _trip_load(trip.pk) if loaded_weight is None else loaded_weight
    available_weight = trip.vehicle.vehicle_type.payload_kg - current_load
    if order.weight_kg > available_weight:
        return (
            f"Vượt tải trọng xe: còn trống {max(0, available_weight):,} kg, "
            f"đơn cần {order.weight_kg:,} kg"
        ).replace(",", ".")

    pickup_province = order.pickup_location.province
    delivery_province = order.delivery_location.province
    origin_province = trip.route.origin_location.province
    destination_province = trip.route.destination_location.province
    if pickup_province != origin_province or delivery_province != destination_province:
        return f"Đơn không khớp tuyến chuyến (lấy: {pickup_province}, giao: {delivery_province})"
    return ""


def _board_context(selected_date, selected_trip_id=None, trip_feedback=None, page_error=""):
    day_start = datetime.combine(selected_date, time.min, tzinfo=BUSINESS_TIME_ZONE)
    day_end = day_start + timedelta(days=1)
    trips = list(
        Trip.objects.filter(planned_start_at__gte=day_start, planned_start_at__lt=day_end)
        .select_related(
            "vehicle__vehicle_type",
            "driver",
            "route__origin_location",
            "route__destination_location",
        )
        .order_by("planned_start_at", "trip_code")
    )
    trip_ids = [trip.pk for trip in trips]
    profit_by_trip = calculate_trip_profits(trips)
    daily_profit = summarize_trip_profits(profit_by_trip.values())
    daily_profit_display = {
        "revenue": format_vnd(daily_profit.revenue_vnd),
        "cost": format_vnd(daily_profit.cost_vnd),
        "profit": format_vnd(daily_profit.profit_vnd),
        "profit_class": "text-rose-700" if daily_profit.profit_vnd < 0 else "text-emerald-700",
        "provisional_trip_count": daily_profit.provisional_trip_count,
    }

    direct_orders_by_trip = {trip_id: [] for trip_id in trip_ids}
    direct_loads = {trip_id: 0 for trip_id in trip_ids}
    for order in (
        Order.objects.filter(trip_id__in=trip_ids)
        .select_related("customer", "pickup_location", "delivery_location")
        .order_by("requested_delivery_at", "order_code")
    ):
        order.weight_display = _format_kg(order.weight_kg)
        direct_orders_by_trip[order.trip_id].append(order)
        direct_loads[order.trip_id] += order.weight_kg

    allocations_by_trip = {trip_id: [] for trip_id in trip_ids}
    allocated_loads = {trip_id: 0 for trip_id in trip_ids}
    for allocation in (
        OrderTripAllocation.objects.filter(trip_id__in=trip_ids)
        .select_related("order", "order__customer")
        .order_by("order__order_code")
    ):
        allocation.weight_display = _format_kg(allocation.weight_kg)
        allocations_by_trip[allocation.trip_id].append(allocation)
        allocated_loads[allocation.trip_id] += allocation.weight_kg

    selected_trip = None
    for trip in trips:
        payload = trip.vehicle.vehicle_type.payload_kg
        trip.direct_orders = direct_orders_by_trip[trip.pk]
        trip.allocations = allocations_by_trip[trip.pk]
        trip.loaded_weight_kg = direct_loads[trip.pk] + allocated_loads[trip.pk]
        trip.remaining_weight_kg = max(0, payload - trip.loaded_weight_kg)
        trip.load_percent = min(100, round(trip.loaded_weight_kg * 100 / payload))
        trip.distance_display = _format_kg(trip.route.distance_km)
        trip.payload_display = _format_kg(payload)
        trip.loaded_display = _format_kg(trip.loaded_weight_kg)
        trip.remaining_display = _format_kg(trip.remaining_weight_kg)
        trip.vehicle.vehicle_type.payload_display = trip.payload_display
        trip.status_class = STATUS_CLASSES[trip.status]
        trip.assigned_count = len(trip.direct_orders) + len(trip.allocations)
        trip.feedback = (trip_feedback or {}).get(trip.pk, "")
        trip.profit = profit_by_trip[trip.pk]
        trip.revenue_display = format_vnd(trip.profit.revenue_vnd)
        trip.cost_display = format_vnd(trip.profit.cost_vnd)
        trip.profit_display = (
            format_vnd(trip.profit.profit_vnd) if trip.profit.profit_vnd is not None else ""
        )
        trip.profit_class = (
            "text-rose-700"
            if trip.profit.profit_vnd is not None and trip.profit.profit_vnd < 0
            else "text-emerald-700"
        )
        if trip.pk == selected_trip_id:
            selected_trip = trip

    pending_orders = list(
        Order.objects.filter(status=Order.Status.CONFIRMED, trip__isnull=True)
        .select_related("customer", "pickup_location", "delivery_location")
        .order_by("requested_delivery_at", "order_code")
    )
    for order in pending_orders:
        order.weight_display = _format_kg(order.weight_kg)
        order.assign_error = (
            _assignment_error(order, selected_trip, selected_trip.loaded_weight_kg)
            if selected_trip
            else "Chọn chuyến trước khi gán đơn"
        )

    return {
        "selected_date": selected_date,
        "selected_date_value": selected_date.isoformat(),
        "trips": trips,
        "trip_count": len(trips),
        "daily_profit": daily_profit_display,
        "pending_orders": pending_orders,
        "pending_count": len(pending_orders),
        "selected_trip": selected_trip,
        "trip_feedback": trip_feedback or {},
        "page_error": page_error,
    }


def _render_board(
    request, selected_date, selected_trip_id=None, trip_feedback=None, page_error="", status=200
):
    context = _board_context(selected_date, selected_trip_id, trip_feedback, page_error)
    if trip_feedback and not any(trip.pk in trip_feedback for trip in context["trips"]):
        context["page_error"] = page_error or next(iter(trip_feedback.values()))
    template = (
        "dispatch/partials/board.html"
        if request.headers.get("HX-Request") == "true"
        else "dispatch/list.html"
    )
    return render(request, template, context, status=status)


def _dispatch_url(selected_date, trip_id):
    url = reverse("dispatch:list")
    query = f"?date={selected_date.isoformat()}"
    if trip_id:
        query += f"&trip={trip_id}"
    return f"{url}{query}"


@login_required
@require_GET
def dispatch_board(request):
    selected_date = _request_date(request)
    selected_trip_id = _request_trip_id(request)
    return _render_board(request, selected_date, selected_trip_id)


def _locked_assignment_objects(order_id, trip_id):
    trip = (
        Trip.objects.select_for_update(of=("self",))
        .select_related(
            "vehicle__vehicle_type",
            "route__origin_location",
            "route__destination_location",
        )
        .filter(pk=trip_id)
        .first()
    )
    order = (
        Order.objects.select_for_update(of=("self",))
        .select_related("pickup_location", "delivery_location")
        .filter(pk=order_id)
        .first()
    )
    return order, trip


@login_required
@require_POST
def assign_order(request):
    selected_date = _request_date(request)
    selected_trip_id = _request_trip_id(request)
    order_id = request.POST.get("order")
    error = ""

    if not selected_trip_id or not order_id or not order_id.isdigit():
        error = "Không tìm thấy chuyến hoặc đơn cần gán"
    else:
        with transaction.atomic():
            order, trip = _locked_assignment_objects(int(order_id), selected_trip_id)
            if order is None or trip is None:
                error = "Không tìm thấy chuyến hoặc đơn cần gán"
            else:
                error = _assignment_error(order, trip)
                if not error:
                    order.trip = trip
                    order.status = Order.Status.ASSIGNED
                    order.updated_at = timezone.now()
                    order.save(update_fields=("trip", "status", "updated_at"))

    feedback = {selected_trip_id: error or "Đã gán đơn vào chuyến"} if selected_trip_id else {}
    if error and not selected_trip_id:
        return _render_board(
            request,
            selected_date,
            None,
            page_error=error,
            status=400 if request.headers.get("HX-Request") != "true" else 200,
        )
    if request.headers.get("HX-Request") == "true":
        return _render_board(
            request,
            selected_date,
            selected_trip_id,
            {selected_trip_id: error} if error else feedback,
        )
    if error:
        return _render_board(request, selected_date, selected_trip_id, feedback, status=400)
    return redirect(_dispatch_url(selected_date, selected_trip_id))


@login_required
@require_POST
def unassign_order(request):
    selected_date = _request_date(request)
    selected_trip_id = _request_trip_id(request)
    order_id = request.POST.get("order")
    error = ""

    if not selected_trip_id or not order_id or not order_id.isdigit():
        error = "Không tìm thấy chuyến hoặc đơn cần bỏ gán"
    else:
        with transaction.atomic():
            trip = Trip.objects.select_for_update(of=("self",)).filter(pk=selected_trip_id).first()
            order = Order.objects.select_for_update(of=("self",)).filter(pk=int(order_id)).first()
            if trip is None or order is None:
                error = "Không tìm thấy chuyến hoặc đơn cần bỏ gán"
            elif order.status in UNASSIGN_BLOCKED_STATUSES:
                error = "Đơn đã vận chuyển, không thể bỏ gán"
            elif order.status != Order.Status.ASSIGNED or order.trip_id != trip.pk:
                error = "Đơn không thuộc chuyến hoặc không ở trạng thái đã gán"
            else:
                order.trip = None
                order.status = Order.Status.CONFIRMED
                order.updated_at = timezone.now()
                order.save(update_fields=("trip", "status", "updated_at"))

    feedback = {selected_trip_id: error or "Đã bỏ gán đơn"} if selected_trip_id else {}
    if error and not selected_trip_id:
        return _render_board(
            request,
            selected_date,
            None,
            page_error=error,
            status=400 if request.headers.get("HX-Request") != "true" else 200,
        )
    if request.headers.get("HX-Request") == "true":
        return _render_board(request, selected_date, selected_trip_id, feedback)
    if error:
        return _render_board(request, selected_date, selected_trip_id, feedback, status=400)
    return redirect(_dispatch_url(selected_date, selected_trip_id))
