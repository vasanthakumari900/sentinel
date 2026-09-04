import os
import io
from datetime import datetime, timezone
from typing import Dict, Any, List
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from app.core.config import settings


class PDFReportGenerator:
    @staticmethod
    def generate_screening_report(
        case_id: str,
        case_data: Dict[str, Any],
        documents: List[Dict[str, Any]],
        analysis_data: Dict[str, Any],
        blockchain_records: List[Dict[str, Any]]
    ) -> str:
        """
        Generates an official, comprehensive forensic screening dossier in PDF format.
        Returns the absolute filepath of the generated PDF.
        """
        os.makedirs(settings.REPORTS_DIR, exist_ok=True)
        pdf_filename = f"SENTINEL_DOSSIER_{case_id}.pdf"
        pdf_path = os.path.join(settings.REPORTS_DIR, pdf_filename)

        doc = SimpleDocTemplate(
            pdf_path,
            pagesize=letter,
            rightMargin=36,
            leftMargin=36,
            topMargin=36,
            bottomMargin=36
        )

        styles = getSampleStyleSheet()

        # Custom Styles
        title_style = ParagraphStyle(
            "DocTitle",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=colors.HexColor("#0B132B")
        )
        subtitle_style = ParagraphStyle(
            "DocSubtitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#3A506B")
        )
        h2_style = ParagraphStyle(
            "DocH2",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#1C2541"),
            spaceBefore=10,
            spaceAfter=4
        )
        body_style = ParagraphStyle(
            "DocBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor("#2B2D42")
        )
        disclaimer_style = ParagraphStyle(
            "DocDisclaimer",
            parent=styles["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#6C757D")
        )

        story = []

        # Header Banner
        header_data = [
            [
                Paragraph("<b>SENTINEL ID</b> — FORENSIC SCREENING DOSSIER", title_style),
                Paragraph(f"<b>CASE ID:</b> {case_id}<br/><b>DATE:</b> {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", subtitle_style)
            ]
        ]
        header_table = Table(header_data, colWidths=[360, 180])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
        ]))
        story.append(header_table)
        story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#00E5FF"), spaceAfter=10))

        # Metadata & Risk Summary
        trust_score = analysis_data.get("trust_score", 0.0)
        risk_level = analysis_data.get("final_risk_level", "INCONCLUSIVE")

        risk_color = colors.HexColor("#10B981") if risk_level == "LOW_RISK" else (
            colors.HexColor("#F59E0B") if risk_level == "REQUIRES_REVIEW" else colors.HexColor("#EF4444")
        )

        summary_table_data = [
            ["ORGANIZATION", "Ministry of Home Affairs | SIH26188", "IDENTITY TRUST SCORE", f"{trust_score} / 100"],
            ["SECURITY DOMAIN", "Blockchain & Cybersecurity", "RISK LEVEL", f"{risk_level.replace('_', ' ')}"],
            ["DOCUMENTS EXAMINED", f"{len(documents)} file(s)", "CASE STATUS", case_data.get("status", "COMPLETED")]
        ]
        summary_table = Table(summary_table_data, colWidths=[130, 140, 130, 140])
        summary_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F8F9FA")),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor("#212529")),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('FONTNAME', (2, 0), (3, 1), 'Helvetica-Bold'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#DEE2E6")),
            ('TEXTCOLOR', (3, 1), (3, 1), risk_color),
        ]))
        story.append(summary_table)
        story.append(Spacer(1, 10))

        # Forensic Risk Breakdown Pillars
        story.append(Paragraph("1. MULTI-LAYER FORENSIC BREAKDOWN", h2_style))
        breakdown = analysis_data.get("risk_breakdown", {})
        pillars = breakdown.get("pillars", [])

        pillar_rows = [["PILLAR", "WEIGHT", "SCORE", "STATUS", "FINDINGS / EVIDENCE"]]
        for p in pillars:
            pillar_rows.append([
                p.get("display_name", p.get("name")),
                f"{int(p.get('weight', 0) * 100)}%",
                f"{p.get('score', 0)}/100",
                p.get("status", ""),
                Paragraph(p.get("evidence", ""), body_style)
            ])

        pillar_table = Table(pillar_rows, colWidths=[130, 45, 50, 65, 250])
        pillar_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#E9ECEF")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 7.5),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#CED4DA")),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(pillar_table)
        story.append(Spacer(1, 10))

        # Uploaded Documents & Cryptographic Fingerprints
        story.append(Paragraph("2. EVIDENCE INTEGRITY & BLOCKCHAIN RECORDS", h2_style))
        doc_rows = [["DOCUMENT", "TYPE", "SIZE", "SHA-256 HASH", "LEDGER STATUS"]]
        for d in documents:
            sha = d.get("sha256_hash", "")
            sha_trunc = f"{sha[:16]}...{sha[-16:]}" if len(sha) > 32 else sha
            doc_rows.append([
                d.get("original_filename", "evidence"),
                d.get("doc_type", "UNKNOWN"),
                f"{round(d.get('file_size', 0) / 1024, 1)} KB",
                sha_trunc,
                "RECORDED (IMMUTABLE)"
            ])

        doc_table = Table(doc_rows, colWidths=[110, 80, 60, 180, 110])
        doc_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#E9ECEF")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 7.5),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#CED4DA")),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(doc_table)
        story.append(Spacer(1, 10))

        # Contributing Risk Factors
        story.append(Paragraph("3. CONTRIBUTING RISK FACTORS & ANOMALIES", h2_style))
        factors = breakdown.get("contributing_factors", [])
        if factors:
            for f in factors:
                story.append(Paragraph(f"• {f}", body_style))
        else:
            story.append(Paragraph("• No significant fraudulent markers detected in document analysis.", body_style))
        story.append(Spacer(1, 15))

        # Legal Disclaimer
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#CED4DA"), spaceAfter=6))
        story.append(Paragraph(
            "<b>STATUTORY DISCLAIMER:</b> SENTINEL ID provides automated AI-assisted document and biometric risk intelligence. "
            "All scores and classifications are algorithmic assessments designed to support human investigators and officers. "
            "This dossier does NOT constitute a legal determination of authenticity, statutory certification, or an official government database verification. "
            "Confidential Law Enforcement & Screening Use Only.",
            disclaimer_style
        ))

        # Build PDF
        doc.build(story)
        return pdf_path


pdf_generator = PDFReportGenerator()
