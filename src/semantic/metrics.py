"""Semantic layer: canonical metric definitions over the RELATIONAL schema.

The text-to-SQL agent composes queries from these named SQL expressions instead
of inventing the math. Expressions assume the `bookings` fact table (alias `b`);
payment-based metrics assume the `payments` table (alias `p`).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Metric:
    name: str
    sql: str          # an aggregate expression; see `applies_to`
    description: str
    applies_to: str = "bookings b"


_NET = "SUM(CASE WHEN b.is_canceled = 0 THEN b.adr * (b.stays_in_weekend_nights + b.stays_in_week_nights) ELSE 0 END)"
_GROSS = "SUM(b.adr * (b.stays_in_weekend_nights + b.stays_in_week_nights))"

METRICS: dict[str, Metric] = {
    "revenue": Metric(
        "revenue", _NET,
        "Net realised revenue (a.k.a. Net Booking Value). Cancelled bookings contribute 0.",
    ),
    "net_booking_value": Metric(
        "net_booking_value", _NET,
        "Realised value of non-cancelled bookings: adr * nights where is_canceled = 0.",
    ),
    "gross_booking_value": Metric(
        "gross_booking_value", _GROSS,
        "Value of all bookings incl. cancellations: adr * nights.",
    ),
    "payments_collected": Metric(
        "payments_collected", "SUM(p.amount)",
        "Total cash collected from the payments table. Reconciles to net booking value. "
        "Use payment_date for cash-flow-over-time questions (vs arrival_date for bookings).",
        applies_to="payments p",
    ),
    "adr": Metric(
        "adr", "AVG(b.adr)",
        "Average Daily Rate: mean room rate per occupied room-night.",
    ),
    "room_nights": Metric(
        "room_nights",
        "SUM(CASE WHEN b.is_canceled = 0 THEN b.stays_in_weekend_nights + b.stays_in_week_nights ELSE 0 END)",
        "Realised room-nights sold (non-cancelled).",
    ),
    "bookings_count": Metric(
        "bookings_count", "COUNT(*)", "Number of booking records (incl. cancellations).",
    ),
    "cancellation_rate": Metric(
        "cancellation_rate", "AVG(b.is_canceled)",
        "Share of bookings cancelled (0..1). Multiply by 100 for a percentage.",
    ),
    "lead_time_avg": Metric(
        "lead_time_avg", "AVG(b.lead_time)", "Average days between booking and arrival.",
    ),
    "revpar": Metric(
        "revpar", f"{_NET} / (h.total_rooms * <days_in_period>)",
        "Revenue Per Available Room = net revenue / (hotel total_rooms * days in period). "
        "Join hotels h for total_rooms; compute days_in_period in the reporting layer.",
    ),
}


def render_metric_catalog() -> str:
    lines = ["| metric | sql expression | applies to | meaning |",
             "| --- | --- | --- | --- |"]
    for m in METRICS.values():
        lines.append(f"| `{m.name}` | `{m.sql}` | `{m.applies_to}` | {m.description} |")
    return "\n".join(lines)
