import io
from datetime import datetime, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_research_report_pdf(
    project: dict[str, Any],
    protein: dict[str, Any] | None,
    analysis: dict[str, Any] | None,
    binding_site: dict[str, Any] | None,
    ranked_candidates: list[dict[str, Any]],
    literature: list[dict[str, Any]],
) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, title=f"PreDock AI Report - {project.get('project_name', '')}")
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph(f"PreDock AI Computational Screening Report", styles["Title"]))
    story.append(Paragraph(f"Project: {project.get('project_name', 'N/A')}", styles["Heading2"]))
    story.append(Paragraph(
        f"Target Disease: {project.get('target_disease') or 'Not specified'} | "
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        styles["Normal"],
    ))
    story.append(Spacer(1, 12))

    # Scientific disclaimer (Section 13 requirement)
    story.append(Paragraph("Scientific Interpretation Notice", styles["Heading3"]))
    story.append(Paragraph(
        "All docking scores (kcal/mol) reported below are computational AutoDock Vina estimates, "
        "not experimentally measured binding affinities (Kd/Ki/IC50). Ranked ligands represent "
        "in silico prioritized candidates only and must never be interpreted as proven drugs without "
        "biochemical and cellular experimental validation.",
        styles["Normal"],
    ))
    story.append(Spacer(1, 12))

    if protein:
        story.append(Paragraph("1. Target Protein Structure & Validation", styles["Heading3"]))
        story.append(Paragraph(
            f"Protein: {protein.get('protein_name')} | File: {protein.get('original_filename')} | "
            f"Format: {protein.get('structure_format')} | Chain: {protein.get('selected_chain') or 'N/A'} | "
            f"Status: {protein.get('validation_status')}",
            styles["Normal"],
        ))
        if analysis:
            warnings = (analysis.get("quality_report") or {}).get("warnings") or []
            story.append(Paragraph(
                f"Analysis software: {analysis.get('software_version') or 'Biopython/Meeko'} | "
                f"Observations: {len(warnings)} warning(s)",
                styles["Normal"],
            ))
            for w in warnings[:8]:
                story.append(Paragraph(f"• {w}", styles["Normal"]))
        story.append(Spacer(1, 10))

    if binding_site:
        story.append(Paragraph("2. Confirmed Binding Site", styles["Heading3"]))
        story.append(Paragraph(
            f"Method: {binding_site.get('identification_method')} | "
            f"Status: {binding_site.get('confirmation_status')} | "
            f"Center: ({binding_site.get('center_x')}, {binding_site.get('center_y')}, {binding_site.get('center_z')}) Å | "
            f"Box: ({binding_site.get('size_x')} × {binding_site.get('size_y')} × {binding_site.get('size_z')}) Å",
            styles["Normal"],
        ))
        story.append(Spacer(1, 10))

    story.append(Paragraph("3. Ranked Computational Docking Candidates", styles["Heading3"]))
    if ranked_candidates:
        table_data = [["Rank", "Ligand", "Formula", "MW", "Vina Score (kcal/mol)", "H-Bonds"]]
        for idx, cand in enumerate(ranked_candidates, start=1):
            table_data.append([
                str(idx),
                str(cand.get("ligand_name", ""))[:28],
                str(cand.get("molecular_formula", "")),
                str(cand.get("molecular_weight", "")),
                f"{cand.get('best_docking_score', 0.0):.2f}",
                str(cand.get("hydrogen_bond_count", 0)),
            ])
        table = Table(table_data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(table)
    else:
        story.append(Paragraph("No completed docking results recorded yet.", styles["Normal"]))
    story.append(Spacer(1, 12))

    if literature:
        story.append(Paragraph("4. Supporting Literature References", styles["Heading3"]))
        for ref in literature[:10]:
            story.append(Paragraph(
                f"• {ref.get('title')} ({ref.get('publication_year') or 'n.d.'}) — "
                f"{ref.get('doi') or ref.get('source_url') or ''}",
                styles["Normal"],
            ))

    doc.build(story)
    return buf.getvalue()
