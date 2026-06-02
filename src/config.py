
"""Central configuration for the hotel conversational agent.

Reads from environment (.env) with sensible defaults so the data/DB pipeline
runs even before any API key is set.
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv optional for the stdlib-only ingestion path
    pass

# --- Paths ---------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_CSV = DATA_DIR / "raw" / "hotel_bookings.csv"
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "hotel.db"))

# --- LLM ------------------------------------------------------------------
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
AGENT_MODEL = os.getenv("AGENT_MODEL", "claude-sonnet-4-6")
GUARD_MODEL = os.getenv("GUARD_MODEL", "claude-haiku-4-5-20251001")

# --- SQL guardrail --------------------------------------------------------
# Only these tables/views may be queried by the text-to-SQL agent.
ALLOWED_TABLES = {
    "hotels", "countries", "room_types", "market_segments", "bookings", "payments",
}
MAX_ROWS = 1000          # LIMIT injected onto agent SQL
QUERY_TIMEOUT_S = 5      # statement timeout

# --- Business config ------------------------------------------------------
# The dataset has no room-inventory count; RevPAR/occupancy need one.
ROOM_INVENTORY = {
    "City Hotel": int(os.getenv("ROOM_INVENTORY_CITY", "300")),
    "Resort Hotel": int(os.getenv("ROOM_INVENTORY_RESORT", "200")),
}
CURRENCY = os.getenv("CURRENCY", "EUR")  # source dataset is a Portuguese hotel chain
