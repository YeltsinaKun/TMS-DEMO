import logging
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from django.db.models import F, Sum

from dispatch.models import OrderTripAllocation, Trip, TripCost
from orders.models import Order

logger = logging.getLogger(__name__)

# Provisional core cost groups; pending confirmation by the business owner.
REQUIRED_COST_TYPES = ("fuel", "toll", "driver_allowance")


@dataclass(slots=True)
class TripProfit:
    trip_id: int
    revenue_vnd: int
    cost_vnd: int
    profit_vnd: int | None
    is_provisional: bool
    provisional_reasons: list[str]
    is_empty_return: bool
    is_cancelled: bool


@dataclass(frozen=True, slots=True)
class TripProfitTotals:
    revenue_vnd: int
    cost_vnd: int
    profit_vnd: int
    provisional_trip_count: int
    trip_count: int


def format_vnd(amount: int) -> str:
    """Format whole VND with dot group separators and a Unicode minus sign."""
    sign = "−" if amount < 0 else ""
    return f"{sign}{abs(amount):,}".replace(",", ".") + " đ"


def count_duplicate_trip_allocations() -> int:
    """Count invalid order/allocation pairs without modifying their source data."""
    return OrderTripAllocation.objects.filter(order__trip_id=F("trip_id")).count()


def calculate_trip_profits(trips: Iterable[Trip]) -> dict[int, TripProfit]:
    """Calculate P&L for a trip set with a fixed number of grouped DB queries."""
    trip_list = list(trips)
    if not trip_list:
        return {}

    trips_by_id = {trip.pk: trip for trip in trip_list}
    active_ids = [trip.pk for trip in trip_list if trip.status != Trip.Status.CANCELLED]
    revenue_by_trip = defaultdict(int)
    cost_by_trip = defaultdict(int)
    cost_types_by_trip = defaultdict(set)

    if active_ids:
        direct_rows = (
            Order.objects.filter(trip_id__in=active_ids)
            .exclude(status=Order.Status.CANCELLED)
            .values("trip_id")
            .annotate(total=Sum("revenue_vnd"))
        )
        for row in direct_rows:
            revenue_by_trip[row["trip_id"]] += int(row["total"] or 0)

        duplicate_pairs = sorted(
            set(
                OrderTripAllocation.objects.filter(
                    trip_id__in=active_ids,
                    order__trip_id=F("trip_id"),
                ).values_list("order_id", "trip_id")
            )
        )
        if duplicate_pairs:
            logger.error(
                "Invalid order_trip_allocations duplicate direct trip assignment: "
                "%s order/trip pair(s) %s; allocation revenue excluded from P&L.",
                len(duplicate_pairs),
                duplicate_pairs,
            )

        allocation_rows = (
            OrderTripAllocation.objects.filter(trip_id__in=active_ids)
            .exclude(order__status=Order.Status.CANCELLED)
            .exclude(order__trip_id=F("trip_id"))
            .values("trip_id")
            .annotate(total=Sum("revenue_vnd_allocated"))
        )
        for row in allocation_rows:
            revenue_by_trip[row["trip_id"]] += int(row["total"] or 0)

        cost_rows = (
            TripCost.objects.filter(trip_id__in=active_ids)
            .values("trip_id", "cost_type_id")
            .annotate(total=Sum("amount_vnd"))
        )
        for row in cost_rows:
            trip_id = row["trip_id"]
            cost_by_trip[trip_id] += int(row["total"] or 0)
            cost_types_by_trip[trip_id].add(row["cost_type_id"])

    summaries = {}
    for trip_id, trip in trips_by_id.items():
        is_cancelled = trip.status == Trip.Status.CANCELLED
        if is_cancelled:
            summaries[trip_id] = TripProfit(
                trip_id=trip_id,
                revenue_vnd=0,
                cost_vnd=0,
                profit_vnd=None,
                is_provisional=False,
                provisional_reasons=[],
                is_empty_return=trip.is_empty_return,
                is_cancelled=True,
            )
            continue

        reasons = []
        if trip.status != Trip.Status.CLOSED:
            reasons.append("Chuyến chưa đóng")
        missing_costs = [
            cost_type
            for cost_type in REQUIRED_COST_TYPES
            if cost_type not in cost_types_by_trip[trip_id]
        ]
        if missing_costs:
            reasons.extend(f"Thiếu chi phí: {cost_type}" for cost_type in missing_costs)

        revenue = revenue_by_trip[trip_id]
        cost = cost_by_trip[trip_id]
        summaries[trip_id] = TripProfit(
            trip_id=trip_id,
            revenue_vnd=revenue,
            cost_vnd=cost,
            profit_vnd=revenue - cost,
            is_provisional=bool(reasons),
            provisional_reasons=reasons,
            is_empty_return=trip.is_empty_return,
            is_cancelled=False,
        )
    return summaries


def calculate_trip_profit(trip: Trip) -> TripProfit:
    """Calculate P&L for one trip using the grouped implementation."""
    return calculate_trip_profits((trip,))[trip.pk]


def summarize_trip_profits(profits: Iterable[TripProfit]) -> TripProfitTotals:
    """Return totals for the supplied trips, excluding cancelled trips."""
    counted = [profit for profit in profits if not profit.is_cancelled]
    return TripProfitTotals(
        revenue_vnd=sum(profit.revenue_vnd for profit in counted),
        cost_vnd=sum(profit.cost_vnd for profit in counted),
        profit_vnd=sum(profit.profit_vnd or 0 for profit in counted),
        provisional_trip_count=sum(profit.is_provisional for profit in counted),
        trip_count=len(counted),
    )
