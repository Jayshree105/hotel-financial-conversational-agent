"""Streamlit chat UI for the hotel financial conversational agent.

Run from the project root:
    streamlit run app/streamlit_app.py

Needs ANTHROPIC_API_KEY in .env and `pip install -r requirements.txt`.
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# Make `src` importable when launched via `streamlit run`.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config
from src.graph import workflow

st.set_page_config(page_title="Hotel Financial Assistant", page_icon="🏨", layout="wide")


# --- Sidebar --------------------------------------------------------------
with st.sidebar:
    st.header("🏨 Hotel Financial Assistant")
    st.caption("Ask about revenue, net booking value, ADR, occupancy, cancellations…")
    st.divider()
    st.subheader("Configuration")
    st.write(f"**Currency:** {config.CURRENCY}")
    st.write(f"**Agent model:** {config.AGENT_MODEL}")
    st.write(f"**Guard model:** {config.GUARD_MODEL}")
    st.write("**Room inventory (RevPAR):**")
    for hotel, rooms in config.ROOM_INVENTORY.items():
        st.write(f"- {hotel}: {rooms}")
    if not config.ANTHROPIC_API_KEY:
        st.error("ANTHROPIC_API_KEY is not set — add it to .env to enable the agents.")
    if not config.DB_PATH.exists():
        st.warning("Database not found. Run `python -m src.ingest.load` first.")
    st.divider()
    st.caption("Try: *“net booking value by hotel in 2016”* · "
               "*“top 5 countries by revenue”* · *“monthly cancellation rate”*")


# --- Intro + starter suggestions ------------------------------------------
INTRO = (
    "👋 **Hi, I'm your Hotel Financial Assistant.**\n\n"
    "I answer questions about the hotel group's bookings and finances — covering the "
    "**City** and **Resort** hotels for arrivals from **July 2015 to August 2017**. "
    "I translate your question into SQL, run it against the database, and explain the "
    "numbers. For any data answer I can also generate a **downloadable Word report** "
    "with KPIs, a chart and the underlying table.\n\n"
    "I can help with **revenue / net booking value, ADR, RevPAR, occupancy, "
    "cancellations, cash collected**, and trends or breakdowns by hotel, country, "
    "market segment, room type and time period.\n\n"
    "Pick a question below to get started, or type your own. 👇"
)

SUGGESTIONS = [
    "What is the total net booking value?",
    "Net booking value by hotel",
    "Top 5 countries by revenue",
    "Revenue by market segment",
    "Monthly revenue trend in 2016",
    "What is the overall cancellation rate?",
    "Cancellation rate by market segment",
    "Average daily rate (ADR) by room type",
    "Revenue by room type",
    "Monthly cash collected in 2016",
]


# --- Chat state -----------------------------------------------------------
if "messages" not in st.session_state:
    st.session_state.messages = []  # list of dicts: {role, content, extras?}


def _render_extras(extras: dict, scope: str = "") -> None:
    """Render KPIs, chart, table, and the Word-report download for an answer.

    `scope` makes element keys unique across chat messages (Streamlit requires
    unique IDs for stateful elements like download_button / dataframe / charts).
    """
    kpis = extras.get("kpis") or []
    if kpis:
        cols = st.columns(min(len(kpis), 4))
        for col, kpi in zip(cols, kpis):
            col.metric(kpi.label, kpi.value, kpi.detail or None)

    result = extras.get("result")
    if result is not None and result.rows:
        import pandas as pd

        df = pd.DataFrame(result.rows, columns=result.columns)
        report = extras.get("report")
        chart = getattr(report, "chart", None)
        if chart is not None and chart.is_valid:
            chart_df = pd.DataFrame({chart.x_label: chart.categories, chart.y_label: chart.values})
            chart_df = chart_df.set_index(chart.x_label)
            draw = st.line_chart if chart.kind == "line" else st.bar_chart
            draw(chart_df)
        with st.expander("Data table", expanded=not (chart and chart.is_valid)):
            st.dataframe(df, use_container_width=True, key=f"df_{scope}")

    sql = extras.get("sql")
    if sql:
        with st.expander("SQL used"):
            st.code(sql, language="sql")

    doc_path = extras.get("doc_path")
    if doc_path and Path(doc_path).exists():
        with open(doc_path, "rb") as f:
            st.download_button(
                "⬇️ Download Word report",
                data=f.read(),
                file_name=Path(doc_path).name,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key=f"dl_{scope}",
            )


# Replay history
for i, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("extras"):
            _render_extras(msg["extras"], scope=f"h{i}")


# --- Turn handling --------------------------------------------------------
typed = st.chat_input("Ask about the hotel's financials…")
prompt = typed or st.session_state.pop("pending_prompt", None)

# Welcome screen with starter suggestions (only before any conversation).
if not st.session_state.messages and not prompt:
    with st.chat_message("assistant"):
        st.markdown(INTRO)
    st.markdown("##### 💡 Try one of these")
    cols = st.columns(2)
    for i, suggestion in enumerate(SUGGESTIONS):
        if cols[i % 2].button(suggestion, key=f"sugg_{i}", use_container_width=True):
            st.session_state.pending_prompt = suggestion
            st.rerun()

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Analyzing…"):
            try:
                state = workflow.run_turn(prompt)
                answer = state.get("answer", "Sorry, I couldn't process that.")
                extras = {
                    "kpis": state.get("kpis"),
                    "result": state.get("result"),
                    "report": state.get("report"),
                    "sql": state.get("sql"),
                    "doc_path": state.get("doc_path"),
                }
            except Exception as e:
                answer, extras = f"⚠️ Something went wrong: {e}", {}
        st.markdown(answer)
        _render_extras(extras, scope=f"live{len(st.session_state.messages)}")

    st.session_state.messages.append({"role": "assistant", "content": answer, "extras": extras})
