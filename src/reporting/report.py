"""Report data model — the format-neutral structure the reporting agent fills in.

`render_markdown()` is pure-stdlib (testable offline). The .docx binding lives in
docx_writer.py so the data assembly can be verified without python-docx installed.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class KPI:
    label: str
    value: str          # pre-formatted, e.g. "€14,394,410.18"
    detail: str = ""    # optional sub-text, e.g. "+12% vs prior year"


@dataclass
class ChartSpec:
    title: str
    x_label: str
    y_label: str
    categories: list[str] = field(default_factory=list)
    values: list[float] = field(default_factory=list)
    kind: str = "bar"   # bar | line

    @property
    def is_valid(self) -> bool:
        return bool(self.categories) and len(self.categories) == len(self.values)


@dataclass
class Report:
    title: str
    question: str
    narrative: str
    generated_at: str                      # ISO timestamp, injected by caller
    kpis: list[KPI] = field(default_factory=list)
    table_columns: list[str] = field(default_factory=list)
    table_rows: list[dict] = field(default_factory=list)
    chart: ChartSpec | None = None
    sql: str = ""

    def render_markdown(self, table_limit: int = 50) -> str:
        out = [f"# {self.title}", "", f"*Generated: {self.generated_at}*", ""]
        out += [f"**Question:** {self.question}", ""]
        if self.kpis:
            out.append("## Key metrics")
            for k in self.kpis:
                line = f"- **{k.label}:** {k.value}"
                if k.detail:
                    line += f" — {k.detail}"
                out.append(line)
            out.append("")
        out += ["## Summary", self.narrative, ""]
        if self.table_columns:
            out.append("## Data")
            out.append("| " + " | ".join(self.table_columns) + " |")
            out.append("| " + " | ".join("---" for _ in self.table_columns) + " |")
            for r in self.table_rows[:table_limit]:
                out.append("| " + " | ".join(str(r.get(c, "")) for c in self.table_columns) + " |")
            if len(self.table_rows) > table_limit:
                out.append(f"\n_…{len(self.table_rows) - table_limit} more rows_")
            out.append("")
        if self.sql:
            out += ["## Query", "```sql", self.sql, "```", ""]
        return "\n".join(out)
