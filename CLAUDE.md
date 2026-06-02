# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

A multi-agent conversational assistant that answers natural-language questions about a
hotel's financial data (net booking value, revenue, ADR, RevPAR, occupancy, cancellations)
over a SQLite database, with input/output guardrails. See `DESIGN.md` for the full design.

**Stack:** LangGraph (orchestration) · Anthropic Claude (Sonnet for agents, Haiku for the
fast guardrail/router) · Streamlit (chat UI) · SQLite (read-only for agents).

## Environment — important

- `venv/` is a **Windows** virtualenv (Python 3.10, `Scripts/*.exe`). The user runs the app
  from **PyCharm on Windows**. It does **not** execute under WSL.
- Claude Code runs under **WSL** with `/usr/bin/python3` (3.14), which has **no pip** and only
  the **stdlib**. So: data ingestion is pure-stdlib and runnable in WSL; anything importing
  `anthropic`, `langgraph`, `python-docx`, `matplotlib`, or `pytest` can only be run on the
  Windows side after `pip install -r requirements.txt`.
- Agents accept an **injectable `llm` function** so their logic is testable offline in WSL
  with a fake LLM (no API key). Preserve this pattern when adding agents.

## Commands

```bash
# Build/refresh the SQLite DB from the CSV (stdlib only — runs anywhere)
python -m src.ingest.load

# Run tests (Windows venv; pytest not in WSL)
python -m pytest -q

# Launch the chat UI (Windows venv, needs ANTHROPIC_API_KEY in .env)
streamlit run app/streamlit_app.py
```

## Architecture / layout

```
data/raw/hotel_bookings.csv   # source data (119,390 rows; Kaggle Hotel Booking Demand)
data/hotel.db                 # generated normalized SQLite, 6 tables (gitignored)
reports/                      # generated .docx reports
src/
  config.py                   # paths, model names, SQL limits, room-inventory config
  llm.py                      # lazy Anthropic wrapper: complete(), classify_json()
  ingest/  schema.sql, load.py
  db/      connection.py (read-only), repository.py (run_query — the Postgres-swap seam)
  semantic/ metrics.py (metric catalog), schema_docs.py (prompt context)
  guardrails/ base.py, input_guard.py, sql_guard.py, output_guard.py
  agents/  text_to_sql.py, reporting.py, clarification.py, supervisor.py
  reporting/ report.py (Report model), docx_writer.py (Word output + chart)
  graph/   workflow.py        # LangGraph wiring (in progress)
app/streamlit_app.py          # chat UI (in progress)
```

## Conventions / invariants

- **Database is normalized** (`src/ingest/schema.sql`): 4 dimensions (`hotels`, `countries`,
  `room_types`, `market_segments`) + fact table `bookings` (FKs to all dims) + transaction
  table `payments` (FK to bookings, synthetic, reconciles to net revenue). FK join paths and
  few-shot join examples live in `src/semantic/schema_docs.py` — the text-to-SQL agent JOINs
  dimensions for readable names.
- **Financial math lives in the semantic layer**, never in agent prose. Agents compose from
  `src/semantic/metrics.py`; report KPIs are computed deterministically from query results.
  - Net Booking Value / "revenue" = net CASE expr `SUM(CASE WHEN is_canceled=0 THEN
    adr*(weekend+week nights) ELSE 0 END)`. Cash collected = `SUM(payments.amount)`.
  - There is **no stored `nights`/`revenue` column** — derive them; no `bookings` view anymore.
- **SQL safety is layered:** static `sql_guard` (SELECT-only, table allowlist, LIMIT, CTE-aware)
  **and** an OS-level read-only connection (`mode=ro` + `PRAGMA query_only`). Keep both.
- **Guardrails fail open** on LLM/transport errors (tier-1 rules still apply) so the chat
  never hard-crashes — but never weaken the static SQL checks.
- Keep `repository.py` the only module that touches the DB driver (eases the future
  SQLite→Postgres swap).
- The dataset has **no room-inventory count**; RevPAR/occupancy use `config.ROOM_INVENTORY`
  (assumption: City=300, Resort=200) — treat these as configurable, not facts.
- No vector DB by design at this scale; `semantic/schema_docs.py` is the seam if one is added.

## Status

Feature-complete offline. Done & verified (19 passing offline tests, all files compile):
data load, read-only DB + repository, semantic layer, all guardrails, all four agents
(fake-LLM tested), `.docx` report writer, LangGraph wiring (`src/graph/workflow.py`),
Streamlit UI (`app/streamlit_app.py`).

Not yet exercised live (needs Windows venv + `ANTHROPIC_API_KEY`): real Claude calls and
`python-docx` rendering — verified by structure/fakes only. Single-turn for now (no
conversation-history threading yet).
