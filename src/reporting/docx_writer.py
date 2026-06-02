"""Render a Report to a Word (.docx) document.

Requires python-docx (and matplotlib for the optional embedded chart). Both are in
requirements.txt; this module is imported lazily so the rest of the system runs
without them installed.
"""
from __future__ import annotations

import io
from pathlib import Path

from src import config
from src.reporting.report import Report, ChartSpec


def _render_chart_png(chart: ChartSpec) -> bytes | None:
    if not chart or not chart.is_valid:
        return None
    try:
        import matplotlib

        matplotlib.use("Agg")  # headless
        import matplotlib.pyplot as plt
    except ImportError:
        return None

    fig, ax = plt.subplots(figsize=(6.5, 3.5))
    if chart.kind == "line":
        ax.plot(chart.categories, chart.values, marker="o")
    else:
        ax.bar(chart.categories, chart.values)
    ax.set_title(chart.title)
    ax.set_xlabel(chart.x_label)
    ax.set_ylabel(chart.y_label)
    fig.autofmt_xdate(rotation=45)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    return buf.getvalue()


def write_docx(report: Report, out_dir: Path | None = None) -> Path:
    """Write the report as a .docx and return its path."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    out_dir = Path(out_dir or (config.PROJECT_ROOT / "reports"))
    out_dir.mkdir(parents=True, exist_ok=True)

    doc = Document()

    doc.add_heading(report.title, level=0)
    meta = doc.add_paragraph()
    run = meta.add_run(f"Generated: {report.generated_at}")
    run.italic = True
    run.font.color.rgb = RGBColor(0x70, 0x70, 0x70)
    doc.add_paragraph(f"Question: {report.question}")

    if report.kpis:
        doc.add_heading("Key metrics", level=1)
        table = doc.add_table(rows=0, cols=2)
        table.style = "Light Grid Accent 1"
        for k in report.kpis:
            cells = table.add_row().cells
            cells[0].text = k.label
            val = k.value + (f"  ({k.detail})" if k.detail else "")
            cells[1].text = val
            cells[0].paragraphs[0].runs[0].bold = True

    doc.add_heading("Summary", level=1)
    doc.add_paragraph(report.narrative)

    png = _render_chart_png(report.chart)
    if png:
        doc.add_heading("Chart", level=1)
        doc.add_picture(io.BytesIO(png), width=Inches(6.0))

    if report.table_columns:
        doc.add_heading("Data", level=1)
        table = doc.add_table(rows=1, cols=len(report.table_columns))
        table.style = "Light List Accent 1"
        for i, col in enumerate(report.table_columns):
            cell = table.rows[0].cells[i]
            cell.text = col
            cell.paragraphs[0].runs[0].bold = True
        for r in report.table_rows[:200]:
            cells = table.add_row().cells
            for i, col in enumerate(report.table_columns):
                cells[i].text = str(r.get(col, ""))

    if report.sql:
        doc.add_heading("Query", level=1)
        p = doc.add_paragraph()
        run = p.add_run(report.sql)
        run.font.name = "Consolas"
        run.font.size = Pt(9)

    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in report.title)[:60]
    path = out_dir / f"{safe or 'report'}_{report.generated_at[:10]}.docx"
    doc.save(path)
    return path
