# Hotel Financial Conversational Agent

A multi-agent assistant that answers natural-language questions about a hotel's financial
data — net booking value, revenue, ADR, RevPAR, occupancy, cancellations — over a SQLite
database, with input/output guardrails. Built with **LangGraph + Anthropic Claude +
Streamlit**.

See [`DESIGN.md`](DESIGN.md) for the architecture and [`CLAUDE.md`](CLAUDE.md) for dev notes.
I
## Architecture

```
input guard ─▶ supervisor (route) ─┬─ smalltalk / help ─────────────▶ answer
                                   └─ data ─▶ clarify ─┬─ ask back ──▶ answer
                                                       └─ text-to-SQL ─▶ reporting ─▶ answer
                                                          (guarded, read-only)   (+ Word .docx)
                                                                                      ▼
                                                                                output guard
```

- **Text-to-SQL agent** — NL → SQL grounded in a semantic metric layer, validated
  (SELECT-only, table allowlist, LIMIT) and run on a read-only SQLite connection, with one
  self-repair retry.
- **Reporting agent** — computes KPIs deterministically from the data, writes an LLM
  narrative, and exports a **Word (`.docx`)** report with a chart and table.
- **Clarification agent** — asks back when a request is ambiguous.
- **Supervisor** — routes intent and synthesizes the answer.
- **Guardrails** — input moderation (injection/off-topic/PII/toxicity) + SQL safety + output PII redaction.

## Setup (Windows / PyCharm)

```bash
# from the project root, with the venv active
pip install -r requirements.txt

# add your key
copy .env.example .env        # then edit .env and set ANTHROPIC_API_KEY

# build the SQLite database from data/raw/hotel_bookings.csv
python -m src.ingest.load

# launch the chat UI
streamlit run app/streamlit_app.py
```

## Tests

```bash
python -m pytest -q          # offline tests (no API key needed)
```

## Data — normalized relational model

Source: [Hotel Booking Demand](https://www.kaggle.com/datasets/jessemostipak/hotel-booking-demand)
— 119,390 real bookings (City + Resort), Jul 2015–Aug 2017. The flat CSV is normalized into
6 related tables (foreign keys enforced); the `payments` table is synthesized to reconcile
with each booking's realised value.

```
hotels ──┐
countries ──┤
room_types ──┼──< bookings (fact) >──── payments (transactions)
market_segments ──┘
```

| Table | Rows | Role |
|-------|------|------|
| `hotels` | 2 | dim: name, total_rooms (RevPAR inventory) |
| `countries` | 178 | dim: code, name, continent |
| `room_types` | 12 | dim: code, description, base_rate |
| `market_segments` | 8 | dim: segment name |
| `bookings` | 119,390 | fact: FKs to dims, adr, nights, dates, cancellation |
| `payments` | 73,545 | transactions: deposit/balance/prepaid per booking |

The dataset has no explicit revenue column; financial metrics are derived in the semantic layer
(`src/semantic/`), and the text-to-SQL agent JOINs dimensions for readable names:

| Metric              | Definition |
|---------------------|------------|
| Net Booking Value / Revenue | `SUM(CASE WHEN is_canceled=0 THEN adr*nights ELSE 0 END)` |
| Gross Booking Value | `SUM(adr * nights)` |
| Cash collected      | `SUM(payments.amount)` (use `payment_date` for cash-flow timing) |
| ADR                 | `AVG(adr)` |
| Cancellation rate   | `AVG(is_canceled)` |
| RevPAR              | net revenue / (hotels.total_rooms × days in period) |

## Notes

- SQLite is built into Python (`sqlite3`) — nothing to install. The database is the single
  file `data/hotel.db`.
- RevPAR/occupancy use a configured room inventory (City=300, Resort=200) since the dataset
  has no room count — adjust in `.env` or `src/config.py`.
- To switch to Postgres later, reimplement `src/db/repository.py` (the only DB-driver seam).
```
