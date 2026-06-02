# Hotel Financial Conversational Agent — Design

A multi-agent conversational system that answers natural-language questions about a
hotel's financial performance (net booking value, revenue, ADR, RevPAR, cancellation
rate, etc.) over a SQLite database, with input/output guardrails.

## 1. Stack decisions

| Concern        | Choice                          | Rationale |
|----------------|---------------------------------|-----------|
| Orchestration  | **LangGraph**                   | Stateful supervisor/multi-agent graphs; the canonical pattern for this topology. |
| LLM            | **Anthropic Claude**            | Sonnet for reasoning/SQL agents, Haiku for the fast guardrail. |
| Interface      | **Streamlit** chat UI           | Fast to build; inline tables + charts. |
| Storage        | **SQLite** (read-only for agent)| Swap to Postgres later behind a repository interface. |
| Financials     | **Semantic layer**              | Metrics derived from raw bookings via views + named SQL definitions. |

## 2. Data — normalized relational model

**Source dataset:** [Hotel Booking Demand](https://www.kaggle.com/datasets/jessemostipak/hotel-booking-demand)
— 119,390 real bookings (City + Resort hotel), Jul 2015–Aug 2017, 31 columns.
Source paper: https://pmc.ncbi.nlm.nih.gov/articles/PMC6297060/

The flat CSV is **normalized into 6 related tables** (foreign keys enforced) so the
text-to-SQL agent works over a realistic relational schema:

```
hotels ──┐
countries ──┤
room_types ──┼──< bookings (fact) >──── payments (transactions)
market_segments ──┘
```

- `hotels` (2), `countries` (178), `room_types` (12), `market_segments` (8) — dimensions.
- `bookings` (119,390) — fact table; FKs to every dimension.
- `payments` (73,545) — synthetic cash transactions (deposit/balance/prepaid), FK to
  bookings; a booking's payments sum to its net booking value.

The dataset has **no explicit revenue column**; financial metrics are derived (semantic layer):

| Metric                     | Definition |
|----------------------------|------------|
| `nights`                   | `stays_in_weekend_nights + stays_in_week_nights` |
| Gross Booking Value (GBV)  | `SUM(adr * nights)` |
| **Net Booking Value (NBV)**| `SUM(CASE WHEN is_canceled=0 THEN adr*nights ELSE 0 END)` |
| Cash collected             | `SUM(payments.amount)` (use `payment_date` for cash-flow timing) |
| ADR                        | `AVG(adr)` |
| Cancellation rate          | `AVG(is_canceled)` |
| RevPAR / Occupancy         | net revenue / (`hotels.total_rooms` × days in period) |

**Dimensions to slice by (via JOIN):** hotel, country, market_segment, room type; plus
on-fact attributes: distribution_channel, customer_type, deposit_type, meal, lead_time,
arrival date, is_repeated_guest.

> Kaggle download needs a Kaggle API token (`~/.kaggle/kaggle.json`) or a manual CSV
> download. A small synthetic fallback generator will be provided so the pipeline runs
> without credentials.

## 3. Architecture

```
User input
   │
   ▼
[ INPUT GUARDRAIL ]  prompt-injection · off-topic · toxicity · PII   (Claude Haiku + rules)
   │ clean
   ▼
[ SUPERVISOR ]  intent classify · decompose · delegate · synthesize · conversation memory
   │
   ├──▶ [ CLARIFICATION ]   asks the user back when the request is ambiguous
   │
   ├──▶ [ TEXT-TO-SQL ]     NL → SQL (uses semantic layer) → SQL guardrail → execute (RO) → rows
   │            │
   │            ▼
   │        SQLite (query_only, table allowlist, LIMIT + timeout)
   │
   └──▶ [ REPORTING ]       KPIs · period-over-period trends · narrative · chart spec
   │
   ▼
[ OUTPUT GUARDRAIL ]  PII leak · numeric sanity
   │
   ▼
Answer (text + table + optional chart)
```

### Agents

- **Supervisor** — routes intent, decomposes multi-part questions, delegates to workers,
  synthesizes the final answer, owns conversation state.
- **Text-to-SQL** — generates SQL constrained by the semantic layer (never invents metric
  math), validates (read-only, allowlist, row/time limits), executes, self-repairs on error.
- **Reporting** — converts result rows into KPIs, trends, and a natural-language narrative;
  emits an optional chart spec.
- **Clarification** — pauses to ask the user when period/hotel/metric is ambiguous.
- *(Retrieval step)* — semantic/schema docs + metric definitions injected into the
  text-to-SQL prompt (the single biggest accuracy lever).

### Guardrails (two-tier)

1. **Input** (fast, pre-supervisor): prompt-injection, off-topic, toxicity, PII — small model + rules.
2. **SQL**: enforce `SELECT`-only, allowlisted tables, inject `LIMIT`, statement timeout, `PRAGMA query_only`.
3. **Output**: PII-leak check, numeric sanity.

## 4. Proposed project structure

```
ConversationalAgent/
├── data/
│   ├── raw/                 # hotel_bookings.csv
│   └── hotel.db             # generated SQLite
├── src/
│   ├── config.py            # settings, room-inventory config, model names
│   ├── llm.py               # Claude client wrapper
│   ├── ingest/
│   │   ├── download.py      # Kaggle download + synthetic fallback
│   │   ├── schema.sql       # tables + derived views
│   │   └── load.py          # CSV → SQLite
│   ├── db/
│   │   ├── connection.py    # read-only connection factory
│   │   └── repository.py    # query interface (Postgres-swap boundary)
│   ├── semantic/
│   │   ├── metrics.py       # NBV, revenue, RevPAR, etc.
│   │   └── schema_docs.py   # table/column docs for prompting
│   ├── guardrails/
│   │   ├── input_guard.py
│   │   ├── sql_guard.py
│   │   └── output_guard.py
│   ├── agents/
│   │   ├── supervisor.py
│   │   ├── text_to_sql.py
│   │   ├── reporting.py
│   │   └── clarification.py
│   └── graph/
│       └── workflow.py      # LangGraph wiring
├── app/
│   └── streamlit_app.py
├── tests/
├── .env.example             # ANTHROPIC_API_KEY=...
├── requirements.txt
└── DESIGN.md
```

## 5. Build phases

1. **Data + DB** — download/synthesize CSV, define `schema.sql` (raw table + `bookings` view
   with `nights`, `gross_value`, `net_value`), load into SQLite.
2. **Semantic layer + DB access** — metric definitions, read-only repository, schema docs.
3. **Guardrails** — input, SQL, output.
4. **Agents** — text-to-SQL → reporting → supervisor → clarification.
5. **LangGraph wiring** — assemble the graph with conversation state.
6. **Streamlit UI** — chat with inline tables/charts.
7. **Tests + eval** — a small suite of NL questions with expected SQL/metrics.
```
