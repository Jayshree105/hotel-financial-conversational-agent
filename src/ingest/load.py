"""Load hotel_bookings.csv into a NORMALIZED relational SQLite DB. Pure stdlib.

Builds dimension tables (hotels, countries, room_types, market_segments), the
bookings fact table with foreign keys, and a synthetic payments transaction table
that reconciles to each booking's realised value.

Usage:
    python -m src.ingest.load
"""
from __future__ import annotations

import csv
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

from src import config

_MONTHS = {
    "January": 1, "February": 2, "March": 3, "April": 4, "May": 5, "June": 6,
    "July": 7, "August": 8, "September": 9, "October": 10, "November": 11, "December": 12,
}

# Minimal lookup so the countries dimension has readable names; unknown codes fall
# back to the code itself. (Source data uses ISO-3 codes.)
_COUNTRY_NAMES = {
    "PRT": ("Portugal", "Europe"), "GBR": ("United Kingdom", "Europe"),
    "FRA": ("France", "Europe"), "ESP": ("Spain", "Europe"),
    "DEU": ("Germany", "Europe"), "ITA": ("Italy", "Europe"),
    "IRL": ("Ireland", "Europe"), "BEL": ("Belgium", "Europe"),
    "NLD": ("Netherlands", "Europe"), "USA": ("United States", "North America"),
    "BRA": ("Brazil", "South America"), "CHE": ("Switzerland", "Europe"),
    "CHN": ("China", "Asia"), "AUT": ("Austria", "Europe"),
    "SWE": ("Sweden", "Europe"), "POL": ("Poland", "Europe"),
    "CAN": ("Canada", "North America"), "AUS": ("Australia", "Oceania"),
    "NOR": ("Norway", "Europe"), "RUS": ("Russia", "Europe"),
}

_ROOM_DESCRIPTIONS = {
    "A": "Standard", "B": "Standard Twin", "C": "Superior", "D": "Deluxe",
    "E": "Deluxe Sea View", "F": "Junior Suite", "G": "Suite", "H": "Family Room",
    "I": "Executive", "K": "Studio", "L": "Penthouse", "P": "Accessible",
}

INT_COLS = {
    "is_canceled", "lead_time", "arrival_date_year", "arrival_date_week_number",
    "arrival_date_day_of_month", "stays_in_weekend_nights", "stays_in_week_nights",
    "adults", "children", "babies", "is_repeated_guest", "booking_changes",
    "days_in_waiting_list", "required_car_parking_spaces", "total_of_special_requests",
}


def _to_int(v, default=0):
    if v in (None, "", "NULL"):
        return default
    try:
        return int(float(v))
    except ValueError:
        return default


def _to_float(v, default=None):
    if v in (None, "", "NULL"):
        return default
    try:
        return float(v)
    except ValueError:
        return default


def _iso(year: int, month_name: str, day: int) -> str | None:
    m = _MONTHS.get(month_name)
    if not m:
        return None
    try:
        return date(year, m, day).isoformat()
    except ValueError:
        return None


def _read_rows(csv_path: Path) -> list[dict]:
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _build_dimensions(rows: list[dict]) -> dict:
    """Collect distinct dimension values and assign stable IDs (sorted)."""
    hotels = sorted({r["hotel"] for r in rows})
    segments = sorted({r["market_segment"] for r in rows if r.get("market_segment")})
    room_codes = sorted(
        {r[c] for r in rows for c in ("reserved_room_type", "assigned_room_type") if r.get(c)}
    )
    countries = sorted(
        {(r.get("country") or "UNK") if (r.get("country") not in (None, "", "NULL")) else "UNK"
         for r in rows}
    )

    hotel_id = {name: i + 1 for i, name in enumerate(hotels)}
    segment_id = {name: i + 1 for i, name in enumerate(segments)}
    room_id = {code: i + 1 for i, code in enumerate(room_codes)}

    return {
        "hotels": [
            (hotel_id[n], n, config.ROOM_INVENTORY.get(n, 250)) for n in hotels
        ],
        "hotel_id": hotel_id,
        "segments": [(segment_id[n], n) for n in segments],
        "segment_id": segment_id,
        "room_types": [
            (room_id[c], c, _ROOM_DESCRIPTIONS.get(c, f"Room {c}"), 60.0 + i * 12.0)
            for i, c in enumerate(room_codes)
        ],
        "room_id": room_id,
        "countries": [
            (c, *_COUNTRY_NAMES.get(c, (c if c != "UNK" else "Unknown", "Unknown")))
            for c in countries
        ],
    }


def _booking_row(idx: int, r: dict, dims: dict) -> tuple:
    country = r.get("country")
    country = country if country not in (None, "", "NULL") else "UNK"
    year = _to_int(r["arrival_date_year"])
    day = _to_int(r["arrival_date_day_of_month"], 1)
    arrival = _iso(year, r["arrival_date_month"], day)
    return (
        idx,
        dims["hotel_id"][r["hotel"]],
        country,
        dims["segment_id"].get(r.get("market_segment")),
        dims["room_id"].get(r.get("reserved_room_type")),
        dims["room_id"].get(r.get("assigned_room_type")),
        r.get("customer_type"),
        r.get("distribution_channel"),
        r.get("meal"),
        r.get("deposit_type"),
        _to_int(r.get("is_repeated_guest")),
        arrival, year, r.get("arrival_date_month"), _to_int(r.get("arrival_date_week_number")),
        _to_int(r.get("lead_time")),
        _to_int(r.get("stays_in_weekend_nights")), _to_int(r.get("stays_in_week_nights")),
        _to_int(r.get("adults")), _to_int(r.get("children")), _to_int(r.get("babies")),
        _to_float(r.get("adr"), 0.0), _to_int(r.get("is_canceled")),
        _to_int(r.get("booking_changes")), _to_int(r.get("days_in_waiting_list")),
        _to_int(r.get("required_car_parking_spaces")), _to_int(r.get("total_of_special_requests")),
        r.get("reservation_status"), r.get("reservation_status_date"),
    )


def _payments_for(booking_id: int, r: dict, next_pid: list) -> list[tuple]:
    """Synthesize realistic payments for a realised (non-cancelled) booking.

    The sum of a booking's payments equals its realised value (adr * nights),
    so SUM(payments.amount) reconciles to net booking value.
    """
    if _to_int(r.get("is_canceled")) != 0:
        return []
    nights = _to_int(r.get("stays_in_weekend_nights")) + _to_int(r.get("stays_in_week_nights"))
    adr = _to_float(r.get("adr"), 0.0) or 0.0
    gross = round(adr * nights, 2)
    if gross <= 0:
        return []

    year = _to_int(r["arrival_date_year"])
    day = _to_int(r["arrival_date_day_of_month"], 1)
    m = _MONTHS.get(r["arrival_date_month"])
    if not m:
        return []
    try:
        arrival = date(year, m, day)
    except ValueError:
        return []
    booking_day = arrival - timedelta(days=_to_int(r.get("lead_time")))
    checkout = arrival + timedelta(days=nights)
    deposit_type = (r.get("deposit_type") or "").strip()

    def pid():
        v = next_pid[0]
        next_pid[0] += 1
        return v

    if deposit_type == "Non Refund":
        return [(pid(), booking_id, "prepaid", gross, booking_day.isoformat())]
    if deposit_type == "Refundable":
        dep = round(gross * 0.30, 2)
        return [
            (pid(), booking_id, "deposit", dep, booking_day.isoformat()),
            (pid(), booking_id, "balance", round(gross - dep, 2), checkout.isoformat()),
        ]
    # 'No Deposit' (default): collected in full at check-out.
    return [(pid(), booking_id, "balance", gross, checkout.isoformat())]


def load(csv_path: Path = config.RAW_CSV, db_path: Path = config.DB_PATH) -> dict:
    if not csv_path.exists():
        sys.exit(f"CSV not found at {csv_path}. Drop hotel_bookings.csv in data/raw/.")

    rows = _read_rows(csv_path)
    dims = _build_dimensions(rows)
    schema_sql = (Path(__file__).parent / "schema.sql").read_text()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Full rebuild: start from a clean file so we never hit a table-vs-view type
    # mismatch from a previous schema version's `bookings` object.
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(schema_sql)
        conn.execute("PRAGMA foreign_keys = ON;")

        conn.executemany("INSERT INTO hotels VALUES (?,?,?)", dims["hotels"])
        conn.executemany("INSERT INTO countries VALUES (?,?,?)", dims["countries"])
        conn.executemany("INSERT INTO room_types VALUES (?,?,?,?)", dims["room_types"])
        conn.executemany("INSERT INTO market_segments VALUES (?,?)", dims["segments"])

        booking_rows = [_booking_row(i + 1, r, dims) for i, r in enumerate(rows)]
        ncols = len(booking_rows[0])
        conn.executemany(
            f"INSERT INTO bookings VALUES ({','.join('?' * ncols)})", booking_rows
        )

        next_pid = [1]
        payment_rows = []
        for i, r in enumerate(rows):
            payment_rows.extend(_payments_for(i + 1, r, next_pid))
        conn.executemany("INSERT INTO payments VALUES (?,?,?,?,?)", payment_rows)

        conn.commit()
        return {
            "hotels": len(dims["hotels"]), "countries": len(dims["countries"]),
            "room_types": len(dims["room_types"]), "market_segments": len(dims["segments"]),
            "bookings": len(booking_rows), "payments": len(payment_rows),
        }
    finally:
        conn.close()


if __name__ == "__main__":
    counts = load()
    print(f"Loaded normalized DB into {config.DB_PATH}")
    for table, n in counts.items():
        print(f"  {table:16} {n:>8,}")
