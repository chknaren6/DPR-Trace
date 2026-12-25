"""Report of factual findings (ISRS 4400 / SRS 4400 analogue) as PDF.

The deliverable an engagement team would hand over: purpose and
restriction on use, procedures performed per workpaper section with
factual results, the risk-rated observations with management responses,
materiality and the summary of differences, the sampling plan and
evaluation, forensic indicators and an integrity appendix that lets any
reader re-verify the content seal. It expresses no opinion and no
assurance; every figure is read from ``build_assurance``.

The report is watermarked DRAFT until the engagement partner has signed
the file in the governance ledger.
"""

from __future__ import annotations

from html import escape
from io import BytesIO
from typing import Any

from dpr_trace.money import format_inr

NAVY = "#0B2545"
BRASS = "#C9A227"
RAG = {"red": "#C0392B", "amber": "#D68910", "green": "#1E8449", "grey": "#7F8C8D"}
RATING_TINT = {"High": "#F4CCCC", "Medium": "#FCE8B2", "Low": "#D9EAD3"}


def _safe(value: Any) -> str:
    text = str(value if value is not None else "")
    for src, dst in (("→", "->"), ("—", "-"), ("–", "-"), ("₹", "Rs "), ("≈", "~"), ("≥", ">="),
                     ("≤", "<="), ("×", "x"), ("−", "-"), ("χ²", "chi-sq"), ("⚑", "!"), ("✓", "ok"),
                     ("✗", "x")):
        text = text.replace(src, dst)
    return text.encode("cp1252", errors="replace").decode("cp1252")


def render_factual_findings_pdf(assurance: dict[str, Any], package: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    buffer = BytesIO()
    page_w, page_h = A4
    engagement = assurance["engagement"]
    state = assurance["state"]
    archived = state["status"] == "ARCHIVED"
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=17 * mm, rightMargin=17 * mm, topMargin=20 * mm, bottomMargin=18 * mm,
        title="Report of Factual Findings — DPR Trace", author="DPR Trace Assurance Suite",
    )
    base = getSampleStyleSheet()
    title = ParagraphStyle("RFTitle", parent=base["Title"], fontName="Helvetica-Bold", fontSize=22, leading=27,
                           alignment=TA_LEFT, textColor=colors.HexColor(NAVY), spaceAfter=4)
    h1 = ParagraphStyle("RFH1", parent=base["Heading2"], fontSize=13, leading=16, textColor=colors.HexColor(NAVY),
                        spaceBefore=12, spaceAfter=6, keepWithNext=1)
    h2 = ParagraphStyle("RFH2", parent=base["Heading3"], fontSize=10.5, leading=13, textColor=colors.HexColor(NAVY),
                        spaceBefore=8, spaceAfter=3, keepWithNext=1)
    body = ParagraphStyle("RFBody", parent=base["BodyText"], fontSize=9, leading=12.5)
    small = ParagraphStyle("RFSmall", parent=base["BodyText"], fontSize=7.6, leading=9.6, wordWrap="CJK")
    mono = ParagraphStyle("RFMono", parent=small, fontName="Courier", fontSize=7.2, leading=9)
    muted = ParagraphStyle("RFMuted", parent=body, textColor=colors.HexColor("#5B6573"), fontSize=8.4)

    def p(value: Any, style=body) -> Paragraph:
        return Paragraph(escape(_safe(value)).replace("\n", "<br/>"), style)

    def grid(rows, widths, header=True, tints=None) -> Table:
        table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        style = [
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#C9CED6")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]
        if header:
            style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
                      ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
        for (col, row), tint in (tints or {}).items():
            style.append(("BACKGROUND", (col, row), (col, row), colors.HexColor(tint)))
        table.setStyle(TableStyle(style))
        return table

    def hdr(*labels) -> list[Paragraph]:
        white = ParagraphStyle("RFHdr", parent=small, textColor=colors.white, fontName="Helvetica-Bold")
        return [p(label, white) for label in labels]

    width = page_w - 34 * mm
    story: list[Any] = []

    # ---- cover
    story += [
        Spacer(1, 24 * mm),
        p("PRIVATE AND CONFIDENTIAL", ParagraphStyle("RFConf", parent=small, textColor=colors.HexColor(BRASS),
                                                     fontName="Helvetica-Bold", fontSize=9)),
        Spacer(1, 4),
        Paragraph("Report of Factual Findings", title),
        p("Machine-assisted agreed-upon procedures over a Detailed Project Report", muted),
        Spacer(1, 10 * mm),
    ]
    cover_rows = [
        ["Engagement", engagement.get("engagement_id")],
        ["Client / project", engagement.get("client") or package.get("project_reference") or "Not supplied"],
        ["Engagement type", engagement.get("engagement_type")],
        ["Run", package["run"]["run_id"]],
        ["Run timestamp (UTC)", package["run"]["timestamp"]],
        ["Rule pack", package["run"]["rule_pack_version"]],
        ["File status", state["status"].replace("_", " ")
         + (f" — partner {state['partner']['actor']}, {state['partner']['timestamp'][:19]} UTC" if archived else
            " — DRAFT, not yet signed by the engagement partner")],
        ["Content seal (Merkle root)", assurance["seal"]["root"]],
        ["Governance ledger head", assurance["chain"]["head"]],
    ]
    story.append(grid([[p(k, small), p(v, mono if "seal" in k.lower() or "ledger" in k.lower() else small)]
                       for k, v in cover_rows], [45 * mm, width - 45 * mm], header=False,
                      tints={(0, i): "#EEF1F5" for i in range(len(cover_rows))}))
    story.append(Spacer(1, 8 * mm))
    tiles = [[p(t["title"], small), p(t["level"].upper(), small), p(t["value"], small), p(t["detail"], small)]
             for t in assurance["tiles"]]
    story.append(grid([hdr("Area", "RAG", "Figure", "Detail"), *tiles],
                      [38 * mm, 16 * mm, 38 * mm, width - 92 * mm],
                      tints={(1, i + 1): {"red": "#F4CCCC", "amber": "#FCE8B2", "green": "#D9EAD3",
                                          "grey": "#E7E9EC"}[t["level"]]
                             for i, t in enumerate(assurance["tiles"])}))
    team = engagement.get("team") or []
    if team:
        story += [Spacer(1, 6 * mm), p("Engagement team", h2),
                  p(" · ".join(f"{m.get('name')} ({m.get('role')})" for m in team), small)]
    story.append(PageBreak())

    # ---- 1 purpose
    story += [
        p("1. Purpose, scope and restriction on use", h1),
        p("We have performed the procedures listed in section 2, which were agreed with the engagement owner, "
          "over the documents and the cost-estimate workbook identified in the run record. The procedures were "
          "performed by DPR Trace, a deterministic validation engine, and evaluated by the engagement team. Each "
          "figure in this report is computed from the run ledger and traceable to a cited page, table row or "
          "worksheet cell."),
        Spacer(1, 4),
        p("Because these procedures do not constitute an audit or a review, we do not express an opinion or any "
          "assurance conclusion. Had we performed additional procedures, other matters might have come to our "
          "attention. Forensic indicators are statistical signals for targeted follow-up; they are not findings "
          "of fraud or error."),
        Spacer(1, 4),
        p("This report is intended solely for the engagement owner and should not be distributed to other parties. "
          "Synthetic or demonstration data, where used, is marked as such in the source manifest."),
        p(f"Overall: {assurance['headline']}.", h2),
    ]

    # ---- 2 procedures
    story.append(p("2. Procedures performed and factual findings", h1))
    by_rule = assurance["stats"]["checks_by_rule"]
    by_wp: dict[str, list[dict[str, Any]]] = {}
    for issue in assurance["register"]["issues"]:
        by_wp.setdefault(issue["wp_ref"], []).append(issue)
    for section in state["sections"]:
        totals = {"PASS": 0, "FINDING": 0, "NOT_ASSESSED": 0}
        for rule in section["rules"]:
            for outcome, count in (by_rule.get(rule) or {}).items():
                totals[outcome] = totals.get(outcome, 0) + count
        prep, rev = section["preparer"] or {}, section["reviewer"] or {}
        block = [
            p(f"{section['wp_ref']} {section['title']}", h2),
            p(f"Standard: {section.get('standard')}. Procedure: {section.get('procedure') or 'see methodology'}",
              small),
        ]
        if section["rules"]:
            block.append(p(f"Results — PASS {totals['PASS']} · FINDING {totals['FINDING']} · NOT ASSESSED "
                           f"{totals['NOT_ASSESSED']} ({', '.join(section['rules'])}).", small))
        block.append(p(f"Prepared: {prep.get('actor') or '—'}   Reviewed: {rev.get('actor') or '—'}", muted))
        issues = by_wp.get(section["wp_ref"], [])
        if issues:
            rows = [hdr("Ref", "Rating", "Observation")]
            rows += [[p(i["ref"], small), p(i["rating"], small), p(i["title"], small)] for i in issues[:12]]
            if len(issues) > 12:
                rows.append([p("", small), p("", small), p(f"… and {len(issues) - 12} more in the register", small)])
            block.append(grid(rows, [16 * mm, 16 * mm, width - 32 * mm],
                              tints={(1, n + 1): RATING_TINT[i["rating"]] for n, i in enumerate(issues[:12])}))
        story.append(KeepTogether(block))

    # ---- 3 observations
    register = assurance["register"]
    story += [PageBreak(), p("3. Observations and management responses", h1),
              p(register["matrix_rule"], muted), Spacer(1, 4)]
    labels_i, labels_p = register["heatmap"]["impact_labels"], register["heatmap"]["pervasiveness_labels"]
    cells = {(c["impact"], c["pervasiveness"]): c for c in register["heatmap"]["cells"]}
    heat_rows = [hdr("Impact \\ Pervasiveness", *labels_p)]
    tints = {}
    for impact in range(4, 0, -1):
        row = [p(labels_i[impact - 1], small)]
        for perv in range(1, 5):
            cell = cells[(impact, perv)]
            row.append(p(f"{cell['count']}" + (f"  ({', '.join(cell['refs'][:4])}{'…' if len(cell['refs']) > 4 else ''})"
                                               if cell["count"] else ""), small))
            tints[(perv, len(heat_rows))] = RATING_TINT[cell["rating"]]
        heat_rows.append(row)
    story.append(grid(heat_rows, [34 * mm] + [(width - 34 * mm) / 4] * 4, tints=tints))
    story.append(Spacer(1, 6))
    for issue in register["issues"]:
        response = issue.get("management_response") or {}
        meta = (f"{issue['rating']} · {issue['wp_ref']} · {issue['rule_id']} · assertions: "
                f"{', '.join(issue['assertions'])} · impact {issue['impact_label']} · "
                f"pervasiveness {issue['pervasiveness_label']}")
        if issue.get("amount_paise"):
            meta += f" · amount {format_inr(issue['amount_paise'])}"
        rows = [
            [p(issue["ref"], ParagraphStyle("RFRef", parent=small, fontName="Helvetica-Bold")), p(issue["title"], small)],
            [p("Classification", small), p(meta, small)],
            [p("Recommendation", small), p(issue.get("recommendation") or "Verify against the cited evidence.", small)],
            [p("Disposition", small), p(issue.get("review_status") or "PENDING", small)],
            [p("Management response", small), p(
                f"{response['response']} — owner {response.get('owner') or 'n/a'}, target "
                f"{response.get('target_date') or 'n/a'}" if response else "Not yet received.", small)],
        ]
        story.append(KeepTogether([grid(rows, [32 * mm, width - 32 * mm], header=False,
                                        tints={(0, 0): RATING_TINT[issue["rating"]]}), Spacer(1, 5)]))

    # ---- 4 materiality
    materiality, sad = assurance["materiality"], assurance["sad"]
    story += [PageBreak(), p("4. Materiality and summary of differences (ISA 320 / ISA 450)", h1)]
    if materiality.get("status") == "COMPUTED":
        rows = [
            ["Benchmark", f"{materiality['benchmark']['label']} — {format_inr(materiality['benchmark']['paise'])}"],
            [f"Overall materiality ({materiality['overall_pct']}%)", format_inr(materiality["overall_paise"])],
            [f"Performance materiality ({materiality['performance_pct']}% of OM)", format_inr(materiality["performance_paise"])],
            [f"Clearly trivial ({materiality['clearly_trivial_pct']}% of OM)", format_inr(materiality["clearly_trivial_paise"])],
            ["Rationale", materiality.get("rationale")],
        ]
        story.append(grid([[p(k, small), p(v, small)] for k, v in rows], [62 * mm, width - 62 * mm], header=False))
        story.append(Spacer(1, 6))
        sad_rows = [hdr("Ref", "Type", "Description", "Amount", "CT")]
        for row in sad["rows"]:
            sad_rows.append([p(row["ref"], small), p(row["type"], small), p(row["description"], small),
                             p(row["amount_inr"], small), p("CT" if row["clearly_trivial"] else "", small)])
        story.append(grid(sad_rows, [15 * mm, 22 * mm, width - 92 * mm, 42 * mm, 13 * mm]))
        story += [Spacer(1, 4), p(
            f"Accumulated (excluding clearly trivial): overstatement {sad['overstatement_inr']}, understatement "
            f"{sad['understatement_inr']}, gross {sad['gross_inr']} — {sad['utilisation_of_pm_pct']}% of performance "
            f"materiality. Indicator: {sad['indicator'].replace('_', ' ')}.", body), p(sad["narrative"], small)]
    else:
        story.append(p(materiality.get("reason"), body))

    # ---- 5 sampling
    plan, evaluation = assurance["sampling"]["plan"], assurance["sampling"]["evaluation"]
    story.append(p("5. Audit sampling — monetary-unit selection (ISA 530)", h1))
    if plan.get("status") == "PLANNED":
        rows = [
            ["Population", f"{plan['population_items']} items · book value {format_inr(plan['book_value_paise'])}"],
            ["Confidence / reliability factor", f"{plan['confidence']} / {plan['reliability_factor']}"],
            ["Tolerable / expected misstatement", f"{format_inr(plan['tolerable_paise'])} / {format_inr(plan['expected_paise'])}"],
            ["Sample", f"n = {plan['planned_sample_size']} · {plan['selected_items']} distinct items · "
                       f"{plan['top_stratum_items']} top-stratum · "
                       + (f"interval {format_inr(plan['interval_paise'])}" if plan.get("interval_paise")
                          else "100% examination")
                       + f" · {plan['coverage_pct']}% of value"],
            ["Selection", f"{plan['method']} (seed hash {plan['seed_hash'][:16]}…)"],
            ["Evaluation", evaluation.get("narrative")],
        ]
        story.append(grid([[p(k, small), p(v, small)] for k, v in rows], [52 * mm, width - 52 * mm], header=False))
    else:
        story.append(p(plan.get("reason"), body))

    # ---- 6 forensics
    forensics = assurance["forensics"]
    story.append(p("6. Forensic data analytics (ISA 240 / ISA 520)", h1))
    if forensics.get("status") == "TESTED":
        rows = [hdr("Test", "Signal", "Result")]
        tints = {}
        for n, indicator in enumerate(forensics["indicators"], start=1):
            rows.append([p(indicator["test"], small), p(indicator["level"].upper(), small), p(indicator["text"], small)])
            tints[(1, n)] = {"red": "#F4CCCC", "amber": "#FCE8B2", "green": "#D9EAD3", "grey": "#E7E9EC"}[indicator["level"]]
        story.append(grid(rows, [46 * mm, 16 * mm, width - 62 * mm], tints=tints))
        story += [Spacer(1, 3), p(forensics.get("disclaimer"), muted)]
    else:
        story.append(p(forensics.get("reason"), body))

    # ---- 7 integrity
    seal, chain = assurance["seal"], assurance["chain"]
    story += [
        p("7. Integrity of this report", h1),
        p("Every run record (sources, evidence, results and findings, excluding mutable review status) is hashed "
          "into a Merkle tree. Any later change to any record changes the root below. Sign-offs, review notes, "
          "decisions, management responses and vouching results are appended to a hash-chained ledger whose "
          "genesis is derived from that root, so the file's governance history is bound to its content.", small),
        Spacer(1, 4),
        grid([[p(k, small), p(v, mono)] for k, v in (
            ("Algorithm", seal["algorithm"]),
            ("Leaves", ", ".join(f"{k} {v}" for k, v in seal["components"].items()) + f" — {seal['leaf_count']} total"),
            ("Merkle root", seal["root"]),
            ("Ledger genesis", chain["genesis"]),
            ("Ledger head", chain["head"]),
            ("Ledger verification", f"{'VERIFIED' if chain['ok'] else 'BROKEN — ' + str(chain['reason'])} "
                                    f"({chain['verified']}/{chain['events']} entries)"),
        )], [36 * mm, width - 36 * mm], header=False),
        Spacer(1, 4),
        p("Re-verify offline: python scripts/verify_seal.py <proof_pack.zip> — recomputes the root and replays the "
          "ledger without trusting this document.", muted),
    ]

    # ---- 8 sign-off
    story.append(p("8. Sign-off", h1))
    signoff_rows = [hdr("Section", "Preparer", "Reviewer")]
    for section in state["sections"]:
        prep, rev = section["preparer"] or {}, section["reviewer"] or {}
        signoff_rows.append([p(f"{section['wp_ref']} {section['title']}", small),
                             p(f"{prep.get('actor') or '—'} {(prep.get('timestamp') or '')[:16]}", small),
                             p(f"{rev.get('actor') or '—'} {(rev.get('timestamp') or '')[:16]}", small)])
    story.append(grid(signoff_rows, [width * 0.46, width * 0.27, width * 0.27]))
    story += [Spacer(1, 6), p(
        f"Engagement partner: {state['partner']['actor']} — signed {state['partner']['timestamp'][:19]} UTC; "
        "file archived and locked." if archived else
        "Engagement partner: not yet signed. This report is a DRAFT.", h2)]

    def decorate(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFillColor(colors.HexColor(NAVY))
        canvas.rect(0, page_h - 9 * mm, page_w, 9 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor(BRASS))
        canvas.rect(0, page_h - 10 * mm, page_w, 1 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.drawString(17 * mm, page_h - 6 * mm, "DPR TRACE · ASSURANCE SUITE")
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(page_w - 17 * mm, page_h - 6 * mm, _safe(engagement.get("engagement_id") or ""))
        canvas.setFillColor(colors.HexColor("#5B6573"))
        canvas.setFont("Helvetica", 7.2)
        canvas.drawString(17 * mm, 10 * mm, f"Seal {assurance['seal']['root'][:24]}… · factual findings, no opinion expressed")
        canvas.drawRightString(page_w - 17 * mm, 10 * mm, f"Page {doc.page}")
        if not archived:
            canvas.setFillColor(colors.Color(0.75, 0.22, 0.17, alpha=0.08))
            canvas.setFont("Helvetica-Bold", 110)
            canvas.translate(page_w / 2, page_h / 2)
            canvas.rotate(40)
            canvas.drawCentredString(0, -30, "DRAFT")
        canvas.restoreState()

    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()
