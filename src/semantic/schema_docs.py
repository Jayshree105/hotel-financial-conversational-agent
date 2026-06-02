"""Schema documentation injected into the text-to-SQL agent prompt.

Describes the normalized relational schema, the foreign-key join paths, the metric
catalog, and a few worked join examples. Small enough to live in-context (no vector
DB needed); this module is the seam if a retrieval backend is added later.
"""
from __future__ import annotations

from src.semantic.metrics import render_metric_catalog

SCHEMA_DOC = """\
Relational schema (SQLite). The fact table is `bookings`; join the dimension tables
for human-readable names. The `payments` table holds cash transactions per booking.

DIMENSION TABLES
  hotels(hotel_id PK, name, total_rooms)
      name = 'City Hotel' | 'Resort Hotel'; total_rooms is inventory for RevPAR.
  countries(country_code PK, country_name, continent)
      country_code is ISO-3 ('PRT','GBR'); 'UNK' = unknown.
  room_types(room_type_id PK, code, description, base_rate)
      code = 'A'..'L' (anonymised); description is a readable label.
  market_segments(segment_id PK, name)
      name = 'Online TA','Offline TA/TO','Direct','Corporate','Groups','Aviation',...

FACT TABLE
  bookings(
    booking_id PK,
    hotel_id              -> hotels.hotel_id,
    country_code          -> countries.country_code,
    segment_id            -> market_segments.segment_id,
    reserved_room_type_id -> room_types.room_type_id,
    assigned_room_type_id -> room_types.room_type_id,
    customer_type, distribution_channel, meal, deposit_type, is_repeated_guest,
    arrival_date (ISO 'YYYY-MM-DD'), arrival_date_year, arrival_date_month (name),
    arrival_date_week_number, lead_time,
    stays_in_weekend_nights, stays_in_week_nights, adults, children, babies,
    adr, is_canceled (1=cancelled), booking_changes, days_in_waiting_list,
    required_car_parking_spaces, total_of_special_requests,
    reservation_status, reservation_status_date)
  Note: there is no stored `nights`/`revenue` column — derive them (see metric catalog).

TRANSACTION TABLE
  payments(payment_id PK, booking_id -> bookings.booking_id,
           payment_type ('deposit'|'balance'|'prepaid'), amount, payment_date ISO)
  Payments exist only for realised (non-cancelled) bookings; a booking's payments
  sum to its net booking value.

FOREIGN-KEY JOIN PATHS
  bookings.hotel_id              = hotels.hotel_id
  bookings.country_code          = countries.country_code
  bookings.segment_id            = market_segments.segment_id
  bookings.reserved_room_type_id = room_types.room_type_id
  payments.booking_id            = bookings.booking_id

Data spans arrivals from July 2015 to August 2017.
"""

FEW_SHOTS = """\
Worked examples (study the JOIN patterns):

Q: Net booking value by hotel
SELECT h.name AS hotel,
       SUM(CASE WHEN b.is_canceled = 0 THEN b.adr*(b.stays_in_weekend_nights+b.stays_in_week_nights) ELSE 0 END) AS net_booking_value
FROM bookings b JOIN hotels h ON b.hotel_id = h.hotel_id
GROUP BY h.name;

Q: Top 5 countries by revenue
SELECT c.country_name,
       ROUND(SUM(CASE WHEN b.is_canceled = 0 THEN b.adr*(b.stays_in_weekend_nights+b.stays_in_week_nights) ELSE 0 END),2) AS revenue
FROM bookings b JOIN countries c ON b.country_code = c.country_code
GROUP BY c.country_name ORDER BY revenue DESC LIMIT 5;

Q: Monthly cash collected in 2016
SELECT substr(p.payment_date,1,7) AS month, ROUND(SUM(p.amount),2) AS collected
FROM payments p
WHERE p.payment_date >= '2016-01-01' AND p.payment_date < '2017-01-01'
GROUP BY month ORDER BY month;

Q: Cancellation rate by market segment
SELECT m.name AS segment, ROUND(AVG(b.is_canceled)*100,2) AS cancellation_pct
FROM bookings b JOIN market_segments m ON b.segment_id = m.segment_id
GROUP BY m.name ORDER BY cancellation_pct DESC;
"""

RULES = """\
Rules:
- Read-only SELECT only. Query the relational tables above; JOIN dimensions for names
  (never expose raw *_id values when a name is available).
- "revenue"/"net booking value" = the net CASE expression (cancellations excluded).
- Cash actually collected = SUM(payments.amount); use payment_date for cash-flow timing,
  arrival_date for booking/demand timing.
- Cancellation rate = AVG(is_canceled). RevPAR needs hotels.total_rooms (see catalog).
- Group time by arrival_date_year / arrival_date_month (month is a NAME) or substr(date,1,7).
- Round monetary aggregates to 2 decimals and alias columns clearly.
"""


def render_schema_context() -> str:
    return (
        f"{SCHEMA_DOC}\n\nMetric catalog:\n{render_metric_catalog()}\n\n"
        f"{FEW_SHOTS}\n{RULES}"
    )
