from __future__ import annotations

import html
from typing import Any

from fpdf import FPDF

from signal_stack.domain.entities import Brief, Company


def _latin1_safe(text: str) -> str:
    return text.encode("latin-1", errors="replace").decode("latin-1")


def render_brief_html(company: Company, brief: Brief) -> str:
    sections_html: list[str] = []

    exec_items = "".join(
        f"<li><strong>[{html.escape(str(it.get('signal_id', ''))[:8])}]</strong> "
        f"{html.escape(str(it.get('claim', '')))}</li>"
        for it in brief.executive_summary
    )
    sections_html.append(
        f"<h2>Executive Summary</h2><ul>{exec_items or '<li>No executive items.</li>'}</ul>"
    )

    section_order = [
        ("customer_signals", "Customer Signals"),
        ("competitor_intelligence", "Competitor Intelligence"),
        ("market_intelligence", "Market Intelligence"),
        ("internal_intelligence", "Internal Intelligence"),
        ("opportunities", "Opportunities"),
        ("risks_and_threats", "Risks & Threats"),
        ("recommended_actions", "Recommended Actions This Week"),
        ("what_to_watch", "What To Watch"),
    ]

    for key, heading in section_order:
        sec: dict[str, Any] = brief.sections.get(key, {})
        items: list[dict[str, Any]] = sec.get("items", [])
        notice = sec.get("empty_notice")
        rows: list[str] = []
        for it in items:
            sid = html.escape(str(it.get("signal_id", ""))[:8])
            if key == "opportunities":
                rows.append(
                    f"<li><strong>[{sid}] {html.escape(str(it.get('title', '')))} "
                    f"({html.escape(str(it.get('priority', '')))})</strong><br/>"
                    f"Evidence: {html.escape(str(it.get('evidence', '')))}<br/>"
                    f"Impact: {html.escape(str(it.get('impact', '')))}<br/>"
                    f"Next step: {html.escape(str(it.get('next_step', '')))}</li>"
                )
            elif key == "recommended_actions":
                rows.append(
                    f"<li><strong>[{sid}] {html.escape(str(it.get('title', '')))}</strong> "
                    f"(Owner: {html.escape(str(it.get('owner', '')))}) — "
                    f"{html.escape(str(it.get('reason', '')))}</li>"
                )
            else:
                badge = "verified" if it.get("verified") else "unverified"
                rows.append(
                    f"<li><strong>[{sid}]</strong> ({badge}) "
                    f"{html.escape(str(it.get('claim', '')))}</li>"
                )
        body = f"<ul>{''.join(rows)}</ul>" if rows else ""
        notice_html = f"<p><em>{html.escape(str(notice))}</em></p>" if notice else ""
        sections_html.append(f"<h2>{heading}</h2>{notice_html}{body}")

    appendix_rows = "".join(
        "<tr>"
        f"<td><code>{html.escape(str(a.get('signal_id', ''))[:8])}</code></td>"
        f"<td><a href=\"{html.escape(str(a.get('source_url', '')))}\">"
        f"{html.escape(str(a.get('source_name', '')))}</a></td>"
        f"<td>{html.escape(str(a.get('published_date', 'unknown')))}</td>"
        f"<td>{html.escape(str(a.get('discovery_date', ''))[:10])}</td>"
        f"<td>{html.escape(str(a.get('evidence_snippet', '')))}</td>"
        f"<td>{'verified' if a.get('verified') else 'unverified'} | "
        f"rel={a.get('source_reliability', 0):.2f}, ev={a.get('evidence_strength', 0):.2f}, "
        f"strat={a.get('strategic_relevance', 0):.2f}</td>"
        "</tr>"
        for a in brief.source_appendix
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{html.escape(brief.title)} - {html.escape(company.name)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 900px; margin: 32px auto; padding: 0 20px; color: #111827; line-height: 1.5; }}
  h1 {{ margin-bottom: 4px; }}
  .meta {{ color: #4b5563; font-size: 13px; margin-bottom: 24px; }}
  h2 {{ margin-top: 28px; border-bottom: 1px solid #e5e7eb; padding-bottom: 4px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 12px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 6px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #f9fafb; }}
</style>
</head>
<body>
  <h1>{html.escape(brief.title)}</h1>
  <div class="meta">
    Company: {html.escape(company.name)} ({html.escape(company.website_url)}) |
    Period: {brief.period_start.date().isoformat()} to {brief.period_end.date().isoformat()} |
    Model: {html.escape(brief.llm_provider)} / {html.escape(brief.llm_model)}
  </div>
  {''.join(sections_html)}
  <h2>Source Appendix</h2>
  <table>
    <thead>
      <tr>
        <th>Signal</th><th>Source</th><th>Published</th><th>Discovered</th><th>Evidence Snippet</th><th>Confidence</th>
      </tr>
    </thead>
    <tbody>{appendix_rows}</tbody>
  </table>
</body>
</html>"""


def render_brief_email_text(company: Company, brief: Brief) -> str:
    lines: list[str] = [
        f"SUBJECT: [{company.name}] {brief.title}",
        f"Period: {brief.period_start.date().isoformat()} to {brief.period_end.date().isoformat()}",
        f"Generated by: {brief.llm_provider} / {brief.llm_model}",
        "",
        "== EXECUTIVE SUMMARY ==",
    ]
    for it in brief.executive_summary:
        lines.append(f"- [{str(it.get('signal_id', ''))[:8]}] {it.get('claim', '')}")

    section_order = [
        ("customer_signals", "CUSTOMER SIGNALS"),
        ("competitor_intelligence", "COMPETITOR INTELLIGENCE"),
        ("market_intelligence", "MARKET INTELLIGENCE"),
        ("internal_intelligence", "INTERNAL INTELLIGENCE"),
        ("opportunities", "OPPORTUNITIES"),
        ("risks_and_threats", "RISKS & THREATS"),
        ("recommended_actions", "RECOMMENDED ACTIONS THIS WEEK"),
        ("what_to_watch", "WHAT TO WATCH"),
    ]
    for key, heading in section_order:
        lines.extend(["", f"== {heading} =="])
        sec: dict[str, Any] = brief.sections.get(key, {})
        if sec.get("empty_notice"):
            lines.append(str(sec["empty_notice"]))
        for it in sec.get("items", []):
            sid = str(it.get("signal_id", ""))[:8]
            if key == "opportunities":
                lines.append(
                    f"- [{sid}] {it.get('title', '')} ({it.get('priority', '')}): "
                    f"{it.get('impact', '')} | Next: {it.get('next_step', '')}"
                )
            elif key == "recommended_actions":
                lines.append(
                    f"- [{sid}] {it.get('title', '')} [Owner: {it.get('owner', '')}] — {it.get('reason', '')}"
                )
            else:
                lines.append(f"- [{sid}] {it.get('claim', '')}")

    lines.extend(["", "== SOURCE APPENDIX =="])
    for a in brief.source_appendix:
        lines.append(
            f"- [{str(a.get('signal_id', ''))[:8]}] {a.get('source_name', '')} | "
            f"{a.get('source_url', '')} | pub={a.get('published_date', 'unknown')} | "
            f"verified={a.get('verified')}"
        )
    return "\n".join(lines)


def render_brief_pdf(company: Company, brief: Brief) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 15)
    pdf.multi_cell(
        pdf.epw,
        8,
        _latin1_safe(f"{brief.title} - {company.name}"),
        new_x="LMARGIN",
        new_y="NEXT",
        wrapmode="CHAR",
    )
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(
        pdf.epw,
        5,
        _latin1_safe(
            f"Period: {brief.period_start.date().isoformat()} to {brief.period_end.date().isoformat()} | "
            f"Model: {brief.llm_provider}/{brief.llm_model}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
        wrapmode="CHAR",
    )
    pdf.ln(4)

    text_body = render_brief_email_text(company, brief)
    for line in text_body.splitlines():
        pdf.set_x(pdf.l_margin)
        if not line.strip():
            pdf.ln(3)
            continue
        if line.startswith("== "):
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(
                pdf.epw,
                6,
                _latin1_safe(line.replace("==", "").strip()),
                new_x="LMARGIN",
                new_y="NEXT",
                wrapmode="CHAR",
            )
            pdf.set_font("Helvetica", "", 9)
        else:
            pdf.multi_cell(
                pdf.epw,
                5,
                _latin1_safe(line),
                new_x="LMARGIN",
                new_y="NEXT",
                wrapmode="CHAR",
            )
    return bytes(pdf.output())
