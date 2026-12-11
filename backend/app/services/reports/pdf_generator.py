import io
from datetime import datetime, timezone
from typing import Any, Dict, List
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from app.services.storage.storage_service import storage_service


def _safe_xml(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def resolve_risk_color(risk_level: str):
    """Maps risk classification labels to ReportLab colors without defaulting unknown levels to red."""
    level = str(risk_level or "").upper()
    if level == "LOW_RISK":
        return colors.HexColor("#10B981")
    if level in ("REQUIRES_REVIEW", "INCONCLUSIVE"):
        return colors.HexColor("#F59E0B")
    if level in ("SUSPICIOUS", "HIGH_FRAUD_RISK"):
        return colors.HexColor("#EF4444")
    return colors.HexColor("#6C757D")


class PDFReportGenerator:
    @staticmethod
    def build_report_bytes(
        case_id: str,
        case_data: Dict[str, Any],
        documents: List[Dict[str, Any]],
        analysis_data: Dict[str, Any],
        blockchain_records: List[Dict[str, Any]],
    ) -> bytes:
        """Builds an official forensic screening dossier PDF in memory with XML escaping."""
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=36,
            leftMargin=36,
            topMargin=36,
            bottomMargin=36,
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "DocTitle",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=colors.HexColor("#0B132B"),
        )
        subtitle_style = ParagraphStyle(
            "DocSubtitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#3A506B"),
        )
        h2_style = ParagraphStyle(
            "DocH2",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#1C2541"),
            spaceBefore=10,
            spaceAfter=4,
        )
        body_style = ParagraphStyle(
            "DocBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor("#2B2D42"),
        )
        disclaimer_style = ParagraphStyle(
            "DocDisclaimer",
            parent=styles["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#6C757D"),
        )

        story = []
        safe_case_id = _safe_xml(case_id)
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

        header_data = [
            [
                Paragraph("<b>SENTINEL ID</b> — FORENSIC SCREENING DOSSIER", title_style),
                Paragraph(f"<b>CASE ID:</b> {safe_case_id}<br/><b>DATE:</b> {now_str}", subtitle_style),
            ]
        ]
        header_table = Table(header_data, colWidths=[360, 180])
        header_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ]
            )
        )
        story.append(header_table)
        story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#00E5FF"), spaceAfter=10))

        trust_score = analysis_data.get("trust_score", 0.0)
        risk_level = str(analysis_data.get("final_risk_level") or "INCONCLUSIVE")
        risk_color = resolve_risk_color(risk_level)

        summary_table_data = [
            ["ORGANIZATION", "Ministry of Home Affairs | SIH26188", "IDENTITY TRUST SCORE", f"{trust_score} / 100"],
            ["SECURITY DOMAIN", "Blockchain & Cybersecurity", "RISK LEVEL", risk_level.replace("_", " ")],
            ["DOCUMENTS EXAMINED", f"{len(documents)} file(s)", "CASE STATUS", str(case_data.get("status", "COMPLETED"))],
        ]
        summary_table = Table(summary_table_data, colWidths=[130, 140, 130, 140])
        summary_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8F9FA")),
                    ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#212529")),
                    ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("FONTNAME", (2, 0), (3, 1), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#DEE2E6")),
                    ("TEXTCOLOR", (3, 1), (3, 1), risk_color),
                ]
            )
        )
        story.append(summary_table)
        story.append(Spacer(1, 10))

        story.append(Paragraph("1. MULTI-LAYER FORENSIC BREAKDOWN", h2_style))
        breakdown = analysis_data.get("risk_breakdown", {}) or {}
        pillars = breakdown.get("pillars", []) or []

        pillar_rows = [["PILLAR", "WEIGHT", "SCORE", "STATUS", "FINDINGS / EVIDENCE"]]
        for p in pillars:
            pillar_rows.append(
                [
                    Paragraph(_safe_xml(p.get("display_name", p.get("name"))), body_style),
                    f"{int(p.get('weight', 0) * 100)}%",
                    f"{p.get('score', 0)}/100",
                    _safe_xml(p.get("status", "INCONCLUSIVE")),
                    Paragraph(_safe_xml(p.get("evidence", "")), body_style),
                ]
            )

        qr_meta = (analysis_data.get("qr_mrz_analysis") or {}).get("qr_analysis") or {}
        mrz_meta = (analysis_data.get("qr_mrz_analysis") or {}).get("mrz_analysis") or {}
        qr_policy = breakdown.get("verification_policy") or {}
        mrz_policy = qr_policy.get("mrz_status_details") or {}
        if qr_meta or qr_policy.get("qr_status"):
            q_status = str(qr_meta.get("consistency_status") or qr_policy.get("qr_status") or "NOT_PRESENT")
            q_decoded = qr_meta.get("payload_decoded")
            q_struct = qr_meta.get("structure_valid")
            q_crypto = qr_meta.get("cryptographic_verification")
            qr_summary_parts = [f"QR Consistency: {q_status}"]
            if q_decoded is not None:
                qr_summary_parts.append(f"Decoded={'YES' if q_decoded else 'NO'}")
            if q_struct is not None:
                qr_summary_parts.append(f"StructureValid={'YES' if q_struct else 'NO'}")
            if q_crypto:
                qr_summary_parts.append(f"CryptoVerification={q_crypto}")
            pillar_rows.append(
                [
                    "QR Payload Telemetry",
                    "-",
                    "-",
                    _safe_xml(q_status),
                    Paragraph(_safe_xml(" | ".join(qr_summary_parts)), body_style),
                ]
            )

        if mrz_meta or mrz_policy.get("mrz_detected") is not None:
            mrz_det = bool(mrz_meta.get("mrz_detected", mrz_policy.get("mrz_detected", False)))
            mrz_chk = mrz_meta.get("checksum_valid", mrz_policy.get("check_digits_valid"))
            mrz_ocr = str(
                mrz_meta.get("ocr_consistency_status")
                or mrz_policy.get("ocr_consistency_status")
                or ("INCONCLUSIVE" if mrz_det else "NOT_PRESENT")
            )
            mrz_auth = bool(mrz_meta.get("document_authenticity_verified", mrz_policy.get("document_authenticity_verified", False)))
            if mrz_det:
                chk_desc = "VALID (NON-CRYPTOGRAPHIC)" if mrz_chk is True else ("INVALID" if mrz_chk is False else "UNKNOWN")
                mrz_row_status = "VALID_SYNTAX" if (mrz_chk is True and mrz_ocr == "CONSISTENT") else ("MISMATCH" if (mrz_chk is False or mrz_ocr == "MISMATCH") else "INCONCLUSIVE")
                mrz_parts = [
                    f"CheckDigits={chk_desc}",
                    f"OCRMatch={mrz_ocr}",
                    f"DocumentAuthenticity={'VERIFIED' if mrz_auth else 'NOT_ESTABLISHED'}",
                ]
            else:
                mrz_row_status = "NOT_PRESENT"
                mrz_parts = ["MRZ not present (NOT_PRESENT)."]
            pillar_rows.append(
                [
                    "MRZ Syntax Telemetry",
                    "-",
                    "-",
                    _safe_xml(mrz_row_status),
                    Paragraph(_safe_xml(" | ".join(mrz_parts)), body_style),
                ]
            )

        pillar_table = Table(pillar_rows, colWidths=[130, 45, 50, 65, 250])
        pillar_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E9ECEF")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CED4DA")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(pillar_table)
        story.append(Spacer(1, 10))

        story.append(Paragraph("2. EVIDENCE INTEGRITY & BLOCKCHAIN RECORDS", h2_style))
        doc_rows = [["DOCUMENT", "TYPE", "SIZE", "SHA-256 HASH", "LEDGER STATUS"]]
        for d in documents:
            sha = str(d.get("sha256_hash", ""))
            sha_trunc = f"{sha[:16]}...{sha[-16:]}" if len(sha) > 32 else sha
            doc_rows.append(
                [
                    _safe_xml(d.get("original_filename", "evidence"))[:40],
                    _safe_xml(d.get("doc_type", "UNKNOWN")),
                    f"{round(d.get('file_size', 0) / 1024, 1)} KB",
                    _safe_xml(sha_trunc),
                    "RECORDED (HASH-CHAINED)" if blockchain_records else "RECORDED",
                ]
            )

        doc_table = Table(doc_rows, colWidths=[110, 80, 60, 180, 110])
        doc_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E9ECEF")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CED4DA")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )
        story.append(doc_table)
        story.append(Spacer(1, 10))

        story.append(Paragraph("3. CONTRIBUTING RISK FACTORS & ANOMALIES", h2_style))
        factors = breakdown.get("contributing_factors", [])
        if factors:
            for f in factors:
                story.append(Paragraph(f"• {_safe_xml(f)}", body_style))
        else:
            story.append(Paragraph("• No significant fraudulent markers detected in document analysis.", body_style))
        story.append(Spacer(1, 15))

        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#CED4DA"), spaceAfter=6))
        story.append(
            Paragraph(
                "<b>STATUTORY DISCLAIMER:</b> SENTINEL ID provides automated AI-assisted document and biometric risk intelligence. "
                "All scores and classifications are algorithmic assessments designed to support human investigators and officers. "
                "This dossier does NOT constitute a legal determination of authenticity, statutory certification, or an official government database verification. "
                "Confidential Law Enforcement & Screening Use Only.",
                disclaimer_style,
            )
        )

        doc.build(story)
        return buffer.getvalue()

    @classmethod
    def generate_screening_report(
        cls,
        case_id: str,
        case_data: Dict[str, Any],
        documents: List[Dict[str, Any]],
        analysis_data: Dict[str, Any],
        blockchain_records: List[Dict[str, Any]],
        artifact_filename: str = "",
    ) -> str:
        """Builds PDF dossier and persists it encrypted on disk."""
        pdf_bytes = cls.build_report_bytes(case_id, case_data, documents, analysis_data, blockchain_records)
        target_name = artifact_filename or f"SENTINEL_DOSSIER_{case_id}.pdf"
        return storage_service.save_report_bytes(target_name, pdf_bytes)


pdf_generator = PDFReportGenerator()
