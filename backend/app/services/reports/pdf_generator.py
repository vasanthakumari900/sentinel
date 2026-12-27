import io
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from app.services.security.pii_redactor import sanitize_audit_text
from app.services.storage.storage_service import storage_service


def _safe_xml(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def _format_bool_flag(
    value: Any,
    true_label: str = "YES",
    false_label: str = "NO",
    missing_label: str = "NOT RECORDED",
) -> str:
    if value is None:
        return missing_label
    return true_label if bool(value) else false_label


def _fmt_score(value: Any, suffix: str = " / 100") -> str:
    if value is None or isinstance(value, bool):
        return "N/A (NOT COMPUTED)"
    try:
        numeric = round(float(value), 1)
    except (TypeError, ValueError):
        return "N/A (NOT COMPUTED)"
    return f"{numeric}{suffix}"


def _format_ela_status(status: Any) -> str:
    raw = str(status or "").strip().upper()
    if not raw:
        return "NOT RECORDED"
    if raw in ("NORMAL", "NORMAL_AUTHENTIC"):
        return "NO_ELA_ANOMALY_DETECTED (LEGACY RECORD — NO ORIGIN PROOF IMPLIED)"
    return raw


def _sanitize_report_text(text: Any, allow_crypto_verified: bool = False) -> str:
    cleaned = str(text if text is not None else "")
    cleaned = cleaned.replace("UNVERIFIED_INSUFFICIENT", "INSUFFICIENT EVIDENCE (NOT ESTABLISHED)")
    if not allow_crypto_verified:
        cleaned = cleaned.replace("CRYPTOGRAPHICALLY_VERIFIED", "CRYPTOGRAPHIC ASSURANCE NOT ESTABLISHED")
    cleaned = re.sub(
        r"\bNORMAL_AUTHENTIC\b",
        "NO_ELA_ANOMALY_DETECTED (LEGACY RECORD)",
        cleaned,
    )
    return cleaned


def _format_assurance_level(level: Any) -> str:
    raw = str(level or "").strip().upper()
    if not raw:
        return "NOT RECORDED (LEGACY RECORD)"
    mapping = {
        "CRYPTOGRAPHICALLY_VERIFIED": "CRYPTOGRAPHICALLY_VERIFIED",
        "CONSISTENCY_CORROBORATED": "CONSISTENCY_CORROBORATED (SIGNAL AGREEMENT ONLY — NOT PROVENANCE PROOF)",
        "SYNTACTIC_AND_HEURISTIC_ONLY": "SYNTACTIC_AND_HEURISTIC_ONLY (NO ISSUER PROOF)",
        "UNVERIFIED_INSUFFICIENT": "INSUFFICIENT EVIDENCE — IDENTITY NOT ESTABLISHED",
        "COMPROMISED_OR_CONTRADICTORY": "COMPROMISED_OR_CONTRADICTORY",
    }
    return mapping.get(raw, _sanitize_report_text(raw))


def _is_crypto_assurance(level: Any) -> bool:
    return str(level or "").strip().upper() == "CRYPTOGRAPHICALLY_VERIFIED"


def _styled_table(
    rows: List[List[Any]],
    col_widths: Sequence[int],
    font_size: float = 7.5,
    repeat_rows: int = 1,
    valign: str = "TOP",
) -> Table:
    header_style = ParagraphStyle(
        "DocTblHdr",
        fontName="Helvetica-Bold",
        fontSize=font_size,
        leading=font_size + 2.0,
        textColor=colors.HexColor("#1C2541"),
    )
    wrapped_rows: List[List[Any]] = []
    for row_idx, row in enumerate(rows):
        if row_idx == 0:
            wrapped_rows.append(
                [Paragraph(f"<b>{_safe_xml(cell)}</b>", header_style) if isinstance(cell, str) else cell for cell in row]
            )
        else:
            wrapped_rows.append(row)

    tbl = Table(wrapped_rows, colWidths=list(col_widths), repeatRows=repeat_rows)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E9ECEF")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), font_size),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CED4DA")),
                ("VALIGN", (0, 0), (-1, -1), valign),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


def _resolve_risk_hex(risk_level: str) -> str:
    level = str(risk_level or "").upper()
    if level == "LOW_RISK":
        return "#10B981"
    if level in ("REQUIRES_REVIEW", "INCONCLUSIVE"):
        return "#F59E0B"
    if level in ("SUSPICIOUS", "HIGH_FRAUD_RISK"):
        return "#EF4444"
    return "#6C757D"


def resolve_risk_color(risk_level: str):
    """Maps risk classification labels to ReportLab colors without defaulting unknown levels to red."""
    return colors.HexColor(_resolve_risk_hex(risk_level))


class PDFReportGenerator:
    @staticmethod
    def build_report_bytes(
        case_id: str,
        case_data: Dict[str, Any],
        documents: List[Dict[str, Any]],
        analysis_data: Dict[str, Any],
        blockchain_records: List[Dict[str, Any]],
        phase_b_decision: Optional[Dict[str, Any]] = None,
        phase_b_history: Optional[List[Dict[str, Any]]] = None,
        phase_c_assessment: Optional[Dict[str, Any]] = None,
    ) -> bytes:
        """Builds an evidence-based forensic screening dossier PDF with XML escaping."""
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
            fontSize=11,
            leading=14,
            textColor=colors.HexColor("#1C2541"),
            spaceBefore=10,
            spaceAfter=4,
            keepWithNext=True,
        )
        body_style = ParagraphStyle(
            "DocBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.0,
            leading=10.5,
            textColor=colors.HexColor("#2B2D42"),
        )
        cell_style = ParagraphStyle(
            "DocCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=7.2,
            leading=9.5,
            textColor=colors.HexColor("#2B2D42"),
        )
        note_style = ParagraphStyle(
            "DocNote",
            parent=styles["Normal"],
            fontName="Helvetica-BoldOblique",
            fontSize=8.0,
            leading=10.5,
            textColor=colors.HexColor("#1C2541"),
        )
        disclaimer_style = ParagraphStyle(
            "DocDisclaimer",
            parent=styles["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#6C757D"),
        )
        section_note_style = ParagraphStyle(
            "DocSectionNote",
            parent=disclaimer_style,
            keepWithNext=True,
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
        story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#00E5FF"), spaceAfter=8))

        breakdown = analysis_data.get("risk_breakdown") or {}
        policy = breakdown.get("verification_policy") or {}

        raw_score = breakdown.get("identity_trust_score")
        if raw_score is None:
            raw_score = analysis_data.get("trust_score")
        if raw_score is None:
            raw_score = breakdown.get("final_trust_score")

        insufficient_usable = breakdown.get("insufficient_usable_evidence")
        if insufficient_usable is None:
            insufficient_usable = policy.get("insufficient_usable_evidence")
        if insufficient_usable is None:
            insufficient_usable = breakdown.get("insufficient_evidence")

        insufficient_assurance = breakdown.get("insufficient_for_assurance")
        if insufficient_assurance is None:
            insufficient_assurance = policy.get("insufficient_for_assurance")

        raw_assurance = breakdown.get("authenticity_assurance_level")
        assurance_label = _format_assurance_level(raw_assurance)
        is_crypto_assured = _is_crypto_assurance(raw_assurance)

        sufficiency_state = (
            breakdown.get("evidence_sufficiency_state")
            or policy.get("evidence_sufficiency_state")
            or "LEGACY_OR_UNSPECIFIED"
        )
        evidence_state_reason = (
            breakdown.get("evidence_state_reason")
            or policy.get("evidence_state_reason")
            or breakdown.get("summary")
            or "Evidence sufficiency rationale not recorded in legacy record."
        )
        calibrated_prob = breakdown.get("calibrated_probability")
        calibrated_prob_str = (
            "YES (CALIBRATED)"
            if calibrated_prob is True
            else "NO (NON-PROBABILISTIC TECHNICAL INDEX)"
        )

        score_display = _fmt_score(raw_score)
        if insufficient_usable is True and raw_score is not None:
            score_display = f"{score_display} (INSUFFICIENT USABLE EVIDENCE)"
        elif raw_score is None:
            score_display = "NOT SCORED (INSUFFICIENT EVIDENCE)"

        risk_level = str(analysis_data.get("final_risk_level") or breakdown.get("risk_level") or "INCONCLUSIVE")
        risk_color = resolve_risk_color(risk_level)
        risk_hex = _resolve_risk_hex(risk_level)

        summary_table_data = [
            [
                Paragraph("<b>ORGANIZATION</b>", cell_style),
                Paragraph("Ministry of Home Affairs | SIH26188", cell_style),
                Paragraph("<b>IDENTITY TRUST SCORE</b>", cell_style),
                Paragraph(f"<b>{_safe_xml(score_display)}</b>", cell_style),
            ],
            [
                Paragraph("<b>SECURITY DOMAIN</b>", cell_style),
                Paragraph("Identity & Forensic Risk Intelligence", cell_style),
                Paragraph("<b>RISK LEVEL</b>", cell_style),
                Paragraph(f'<font color="{risk_hex}"><b>{_safe_xml(risk_level.replace("_", " "))}</b></font>', cell_style),
            ],
            [
                Paragraph("<b>DOCUMENTS EXAMINED</b>", cell_style),
                Paragraph(f"{len(documents)} file(s)", cell_style),
                Paragraph("<b>CASE STATUS</b>", cell_style),
                Paragraph(_safe_xml(str(case_data.get("status") or "COMPLETED")), cell_style),
            ],
            [
                Paragraph("<b>AUTHENTICITY ASSURANCE LEVEL</b>", cell_style),
                Paragraph(_safe_xml(assurance_label), cell_style),
                Paragraph("<b>CALIBRATED PROBABILITY</b>", cell_style),
                Paragraph(_safe_xml(calibrated_prob_str), cell_style),
            ],
            [
                Paragraph("<b>EVIDENCE SUFFICIENCY STATE</b>", cell_style),
                Paragraph(_safe_xml(str(sufficiency_state).replace("_", " ")), cell_style),
                Paragraph("<b>INSUFFICIENT USABLE EVIDENCE</b>", cell_style),
                Paragraph(_safe_xml(_format_bool_flag(insufficient_usable)), cell_style),
            ],
            [
                Paragraph("<b>INSUFFICIENT FOR ASSURANCE</b>", cell_style),
                Paragraph(_safe_xml(_format_bool_flag(insufficient_assurance)), cell_style),
                Paragraph("<b>CRYPTO ASSURANCE SUPPORTED</b>", cell_style),
                Paragraph("YES" if is_crypto_assured else "NO", cell_style),
            ],
            [
                Paragraph("<b>EVIDENCE STATE REASON</b>", cell_style),
                Paragraph(_safe_xml(_sanitize_report_text(evidence_state_reason)), cell_style),
                "",
                "",
            ],
        ]
        summary_table = Table(summary_table_data, colWidths=[125, 150, 125, 140])
        summary_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8F9FA")),
                    ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#212529")),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#DEE2E6")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("TEXTCOLOR", (3, 1), (3, 1), risk_color),
                    ("SPAN", (1, 6), (3, 6)),
                ]
            )
        )
        story.append(summary_table)
        story.append(Spacer(1, 6))
        story.append(
            Paragraph(
                "Identity Trust Score is a non-probabilistic technical assessment score. "
                "It is not an authenticity probability, identity guarantee, or proof of issuer authenticity.",
                note_style,
            )
        )
        story.append(Spacer(1, 8))

        # ------------------------------------------------------------------
        # 1. SCORE DIMENSIONS
        # ------------------------------------------------------------------
        story.append(Paragraph("1. SCORE DIMENSIONS (TECHNICAL ASSESSMENT BREAKDOWN)", h2_style))
        dims = breakdown.get("score_dimensions") or {}
        dim_rows = [
            ["DIMENSION", "SCORE", "SCOPE & INTERPRETATION"],
            [
                Paragraph("<b>Evidence Coverage Score</b>", cell_style),
                Paragraph(_safe_xml(_fmt_score(dims.get("evidence_coverage_score"))), cell_style),
                Paragraph("Share of applicable required evidence checks executed and readable.", cell_style),
            ],
            [
                Paragraph("<b>Technical Validity Score</b>", cell_style),
                Paragraph(_safe_xml(_fmt_score(dims.get("technical_validity_score"))), cell_style),
                Paragraph("Document structure, syntax, and eligible checks (Noise & ORB carry 0.0 weight).", cell_style),
            ],
            [
                Paragraph("<b>Consistency Score</b>", cell_style),
                Paragraph(_safe_xml(_fmt_score(dims.get("consistency_score"))), cell_style),
                Paragraph("Identity attribute agreement across QR, MRZ, OCR, and cross-document checks.", cell_style),
            ],
        ]
        story.append(_styled_table(dim_rows, [145, 115, 280]))
        story.append(Spacer(1, 8))

        # ------------------------------------------------------------------
        # 2. EVIDENCE CHECKS LEDGER
        # ------------------------------------------------------------------
        story.append(Paragraph("2. EVIDENCE CHECKS LEDGER", h2_style))
        evidence_checks = breakdown.get("evidence_checks")
        if isinstance(evidence_checks, list) and len(evidence_checks) > 0:
            ledger_rows = [
                [
                    "DOCUMENT / CHECK",
                    "APPLICABILITY & TIER",
                    "OUTCOME & CALIBRATION",
                    "SCORING",
                    "EXPLANATION",
                ]
            ]
            for chk in evidence_checks:
                if not isinstance(chk, dict):
                    continue
                doc_id_str = _safe_xml(chk.get("document_id") or "-")
                doc_type_str = _safe_xml(chk.get("document_type") or "-")
                check_id_str = _safe_xml(chk.get("check_id") or "-")
                dim_str = _safe_xml(chk.get("dimension") or "-")

                raw_avail = str(chk.get("availability") or "-").upper()
                explicit_app = chk.get("applicable")
                if explicit_app is not None:
                    app_str = "YES" if bool(explicit_app) else "NO"
                elif raw_avail == "NOT_APPLICABLE":
                    app_str = "NO (NOT_APPLICABLE)"
                elif chk.get("required_for_coverage") is True:
                    app_str = "YES (REQUIRED)"
                elif chk.get("required_for_coverage") is False:
                    app_str = "YES (OPTIONAL)"
                else:
                    app_str = "YES"
                avail_str = _safe_xml(chk.get("availability") or "-")
                tier_str = _safe_xml(chk.get("evidence_tier") or "-")

                outcome_str = _safe_xml(chk.get("outcome") or "-")
                cal_str = _safe_xml(chk.get("calibration_status") or "-")

                eligible_str = _format_bool_flag(chk.get("scoring_eligible"), "ELIGIBLE", "EXCLUDED", "-")
                norm_str = _fmt_score(chk.get("normalized_score"), "/100") if chk.get("normalized_score") is not None else "N/A"
                wt_val = chk.get("weight")
                pts_val = chk.get("points_earned")
                wt_str = f"{wt_val}" if wt_val is not None else "-"
                pts_str = f"{pts_val}" if pts_val is not None else "-"

                exp_raw = chk.get("explanation") or "-"
                exp_clean = _sanitize_report_text(exp_raw, allow_crypto_verified=is_crypto_assured)

                ledger_rows.append(
                    [
                        Paragraph(
                            f"<b>Doc:</b> {doc_id_str}<br/>"
                            f"<b>Type:</b> {doc_type_str}<br/>"
                            f"<b>Check:</b> {check_id_str}<br/>"
                            f"<b>Dim:</b> {dim_str}",
                            cell_style,
                        ),
                        Paragraph(
                            f"<b>Applicable:</b> {app_str}<br/>"
                            f"<b>Avail:</b> {avail_str}<br/>"
                            f"<b>Tier:</b> {tier_str}",
                            cell_style,
                        ),
                        Paragraph(
                            f"<b>Outcome:</b> {outcome_str}<br/>"
                            f"<b>Cal:</b> {cal_str}",
                            cell_style,
                        ),
                        Paragraph(
                            f"<b>{eligible_str}</b><br/>"
                            f"<b>Score:</b> {_safe_xml(norm_str)}<br/>"
                            f"<b>Wt:</b> {_safe_xml(wt_str)} | <b>Pts:</b> {_safe_xml(pts_str)}",
                            cell_style,
                        ),
                        Paragraph(_safe_xml(exp_clean), cell_style),
                    ]
                )
            story.append(_styled_table(ledger_rows, [105, 95, 90, 75, 175], font_size=7.0, repeat_rows=1))
        else:
            story.append(
                Paragraph(
                    "No structured Stage 3 evidence checks recorded (historical record or baseline checks unavailable).",
                    body_style,
                )
            )
        story.append(Spacer(1, 8))

        # ------------------------------------------------------------------
        # 3. EXCLUDED DIAGNOSTIC SIGNALS (WEIGHT = 0.0)
        # ------------------------------------------------------------------
        story.append(Paragraph("3. EXCLUDED DIAGNOSTIC SIGNALS (SCORING WEIGHT = 0.0)", h2_style))
        excluded_signals = breakdown.get("excluded_diagnostic_signals")
        diag_rows = [["SIGNAL / CHECK", "DOCUMENT", "WEIGHT", "EXCLUSION / CALIBRATION NOTE"]]
        seen_ids = set()
        if isinstance(excluded_signals, list):
            for sig in excluded_signals:
                if not isinstance(sig, dict):
                    continue
                sig_id = str(sig.get("check_id") or "diagnostic_signal")
                seen_ids.add(sig_id.lower())
                diag_rows.append(
                    [
                        Paragraph(_safe_xml(sig_id), cell_style),
                        Paragraph(_safe_xml(sig.get("document_id") or "-"), cell_style),
                        Paragraph(f"{sig.get('weight', 0.0)} (Diagnostic Only)", cell_style),
                        Paragraph(_safe_xml(_sanitize_report_text(sig.get("reason") or "Diagnostic telemetry only; weight 0.0.")), cell_style),
                    ]
                )
        if "noise_inconsistency" not in seen_ids:
            diag_rows.append(
                [
                    Paragraph("Noise Inconsistency", cell_style),
                    Paragraph("ALL", cell_style),
                    Paragraph("0.0 (Diagnostic Only)", cell_style),
                    Paragraph("Uncalibrated heuristic diagnostic telemetry only; weight 0.0 in Trust Score.", cell_style),
                ]
            )
        if "orb_copy_move" not in seen_ids:
            diag_rows.append(
                [
                    Paragraph("ORB Copy-Move", cell_style),
                    Paragraph("ALL", cell_style),
                    Paragraph("0.0 (Diagnostic Only)", cell_style),
                    Paragraph("Uncalibrated heuristic diagnostic telemetry only; weight 0.0 in Trust Score.", cell_style),
                ]
            )
        story.append(_styled_table(diag_rows, [135, 75, 90, 240]))
        story.append(Spacer(1, 8))

        # ------------------------------------------------------------------
        # 4. QR AND MRZ RESULTS (PER-DOCUMENT + LEGACY FALLBACK)
        # ------------------------------------------------------------------
        story.append(Paragraph("4. QR AND MRZ VALIDATION RESULTS", h2_style))
        story.append(
            Paragraph(
                "Note: MRZ check digits are syntactic integrity checks only and are NOT cryptographic authentication. "
                "Unsigned QR payload consistency indicates local agreement with OCR text only and is NOT issuer authentication.",
                section_note_style,
            )
        )
        story.append(Spacer(1, 4))

        qr_mrz = analysis_data.get("qr_mrz_analysis") or {}
        per_doc_qr = qr_mrz.get("per_document_qr")
        per_doc_mrz = qr_mrz.get("per_document_mrz")
        qr_meta = qr_mrz.get("qr_analysis") or {}
        mrz_meta = qr_mrz.get("mrz_analysis") or {}
        mrz_policy = policy.get("mrz_status_details") or {}
        has_per_doc_qr = isinstance(per_doc_qr, list) and len(per_doc_qr) > 0
        has_per_doc_mrz = isinstance(per_doc_mrz, list) and len(per_doc_mrz) > 0

        if has_per_doc_qr:
            qr_rows = [["DOCUMENT / TYPE", "DETECTED / DECODED", "CONSISTENCY", "PAYLOAD & ISSUER SCOPE"]]
            for q_item in per_doc_qr:
                if not isinstance(q_item, dict):
                    continue
                q_doc = _safe_xml(q_item.get("document_id") or "-")
                q_type = _safe_xml(q_item.get("doc_type") or "-")
                q_det = "YES" if q_item.get("detected") else "NO"
                q_dec = _format_bool_flag(q_item.get("payload_decoded"), "YES", "NO", "-")
                q_st = str(q_item.get("consistency_status") or "NOT_PRESENT")
                q_crypto = str(q_item.get("cryptographic_verification") or "NOT_APPLICABLE")
                if q_crypto.upper() == "VERIFIED" and not is_crypto_assured:
                    q_crypto = "NOT_SUPPORTED_UNASSURED"
                q_notes = _sanitize_report_text(q_item.get("notes") or "")
                qr_rows.append(
                    [
                        Paragraph(f"<b>{q_doc}</b><br/>{q_type}", cell_style),
                        Paragraph(
                            f"Detected: {q_det}<br/>Decoded: {q_dec}<br/>"
                            f"Required: {_format_bool_flag(q_item.get('qr_required'), 'YES', 'NO', 'CONDITIONAL')}",
                            cell_style,
                        ),
                        Paragraph(_safe_xml(q_st), cell_style),
                        Paragraph(
                            f"CryptoVerification={_safe_xml(q_crypto)} (unsigned QR consistency is not issuer authentication)"
                            + (f"<br/>{_safe_xml(q_notes)}" if q_notes else ""),
                            cell_style,
                        ),
                    ]
                )
            story.append(_styled_table(qr_rows, [110, 95, 95, 240]))
            story.append(Spacer(1, 6))

        if has_per_doc_mrz:
            mrz_rows = [["DOCUMENT / TYPE", "DETECTED / FORMAT", "CHECKSUM / OCR", "AUTHENTICITY SCOPE"]]
            for m_item in per_doc_mrz:
                if not isinstance(m_item, dict):
                    continue
                m_doc = _safe_xml(m_item.get("document_id") or "-")
                m_type = _safe_xml(m_item.get("doc_type") or "-")
                m_det = bool(m_item.get("mrz_detected"))
                m_fmt = _safe_xml(m_item.get("mrz_format") or ("UNKNOWN" if m_det else "NONE"))
                m_chk = m_item.get("checksum_valid")
                chk_txt = (
                    "VALID (NON-CRYPTOGRAPHIC SYNTAX)"
                    if m_chk is True
                    else ("INVALID" if m_chk is False else ("UNKNOWN" if m_det else "NOT_PRESENT"))
                )
                m_ocr = str(m_item.get("ocr_consistency_status") or ("INCONCLUSIVE" if m_det else "NOT_PRESENT"))
                m_auth_flag = bool(m_item.get("document_authenticity_verified")) and is_crypto_assured
                m_auth_str = "CRYPTOGRAPHICALLY_VERIFIED" if m_auth_flag else "NOT_ESTABLISHED"
                m_notes = _sanitize_report_text(m_item.get("notes") or "")
                mrz_rows.append(
                    [
                        Paragraph(f"<b>{m_doc}</b><br/>{m_type}", cell_style),
                        Paragraph(f"Detected: {'YES' if m_det else 'NO'}<br/>Format: {m_fmt}", cell_style),
                        Paragraph(f"CheckDigits: {_safe_xml(chk_txt)}<br/>OCRMatch: {_safe_xml(m_ocr)}", cell_style),
                        Paragraph(
                            f"DocumentAuthenticity={m_auth_str} (NON-CRYPTOGRAPHIC check digits only)"
                            + (f"<br/>{_safe_xml(m_notes)}" if m_notes else ""),
                            cell_style,
                        ),
                    ]
                )
            story.append(_styled_table(mrz_rows, [110, 95, 115, 220]))
            story.append(Spacer(1, 6))

        if not has_per_doc_qr and not has_per_doc_mrz:
            agg_qr_st = str(qr_meta.get("consistency_status") or policy.get("qr_status") or "NOT_PRESENT")
            agg_mrz_det = bool(mrz_meta.get("mrz_detected", mrz_policy.get("mrz_detected", False)))
            agg_mrz_st = (
                str(mrz_meta.get("ocr_consistency_status") or mrz_policy.get("ocr_consistency_status") or "INCONCLUSIVE")
                if agg_mrz_det
                else "NOT_PRESENT"
            )
            agg_rows = [
                ["SIGNAL", "SUMMARY STATUS", "SCOPE / INTERPRETATION"],
                [
                    Paragraph("<b>QR Payload (Legacy / Summary)</b>", cell_style),
                    Paragraph(_safe_xml(agg_qr_st), cell_style),
                    Paragraph("No per-document QR array recorded; showing top-level status without issuer proof.", cell_style),
                ],
                [
                    Paragraph("<b>MRZ Syntax (Legacy / Summary)</b>", cell_style),
                    Paragraph(_safe_xml(agg_mrz_st), cell_style),
                    Paragraph("DocumentAuthenticity=NOT_ESTABLISHED (NON-CRYPTOGRAPHIC check digits only).", cell_style),
                ],
            ]
            story.append(_styled_table(agg_rows, [130, 110, 300]))
            story.append(Spacer(1, 6))

        # ------------------------------------------------------------------
        # 5. FORENSIC, BIOMETRIC, SYNTHETIC MEDIA & CROSS-DOCUMENT TELEMETRY
        # ------------------------------------------------------------------
        story.append(Paragraph("5. BIOMETRIC, SYNTHETIC MEDIA, CROSS-DOCUMENT & ELA TELEMETRY", h2_style))
        face_meta = analysis_data.get("face_analysis") or {}
        synth_meta = analysis_data.get("synthetic_media_analysis") or {}
        cross_meta = analysis_data.get("cross_document_analysis") or {}

        face_status = str(face_meta.get("match_status") or "NOT_RECORDED")
        face_state = str(
            face_meta.get("analysis_state")
            or ("NOT_RECORDED" if not face_meta else "EXECUTED")
        )
        face_sim = None if face_state == "CONSENT_WITHDRAWN" else face_meta.get("similarity_score")
        face_sim_txt = f"{round(float(face_sim), 1)}%" if face_sim is not None else "N/A"
        face_cal = bool(face_meta.get("calibrated"))
        if face_state == "CONSENT_WITHDRAWN":
            face_scope = "BIOMETRIC DATA WITHDRAWN & SCRUBBED (EXCLUDED FROM ASSESSMENT)"
        else:
            face_scope = (
                "CALIBRATED BIOMETRIC MATCHING"
                if face_cal
                else "UNCALIBRATED HOG/GRAYSCALE HEURISTIC (NOT CALIBRATED BIOMETRIC IDENTIFICATION)"
            )
        face_details = _sanitize_report_text(face_meta.get("details") or "")

        synth_state = str(
            synth_meta.get("analysis_state")
            or synth_meta.get("status")
            or ("NOT_CONFIGURED" if synth_meta.get("synthetic_risk") == "UNCONFIGURED" else ("EXECUTED" if synth_meta else "NOT_RECORDED"))
        )
        synth_risk = str(synth_meta.get("synthetic_risk") or "UNCONFIGURED")
        synth_onnx = "YES" if synth_meta.get("onnx_inference_executed") else "NO"
        synth_method_raw = str(
            synth_meta.get("method")
            or ("2D_FFT_SPECTRAL_HEURISTIC_UNCALIBRATED" if synth_state == "EXECUTED" else "NONE")
        )
        synth_method = (
            "2D FFT Spectral Heuristic (Uncalibrated)"
            if synth_method_raw == "2D_FFT_SPECTRAL_HEURISTIC_UNCALIBRATED"
            else synth_method_raw.replace("_", " ")
        )
        synth_var = None if synth_state == "CONSENT_WITHDRAWN" else synth_meta.get("azimuthal_variance")
        synth_var_txt = f"{round(float(synth_var), 3)}" if synth_var is not None else "N/A"
        synth_exp = _sanitize_report_text(
            "Biometric consent withdrawn; synthetic portrait telemetry scrubbed and excluded."
            if synth_state == "CONSENT_WITHDRAWN"
            else (synth_meta.get("explanation") or synth_meta.get("status_explanation") or "")
        )

        cross_status = str(cross_meta.get("cross_check_status") or "NOT_RECORDED")
        cross_count = cross_meta.get("documents_evaluated_count")
        cross_sum = _sanitize_report_text(cross_meta.get("summary") or "No cross-document telemetry recorded.")

        aux_rows = [
            ["MODULE", "STATE / STATUS", "METRICS", "INTERPRETATION & CALIBRATION"],
            [
                Paragraph("<b>Biometric Face Similarity</b>", cell_style),
                Paragraph(
                    f"State: {_safe_xml(face_state)}<br/>Match: {_safe_xml(face_status)}<br/>"
                    f"Mode: {_safe_xml(face_meta.get('screening_mode') or 'UNSPECIFIED')}",
                    cell_style,
                ),
                Paragraph(
                    f"Similarity: {_safe_xml(face_sim_txt)}<br/>"
                    f"CalibratedProb: {_format_bool_flag(face_meta.get('calibrated_probability'), 'YES', 'NO', 'NO')}",
                    cell_style,
                ),
                Paragraph(
                    f"{_safe_xml(face_scope)}" + (f"<br/>{_safe_xml(face_details)}" if face_details else ""),
                    cell_style,
                ),
            ],
            [
                Paragraph("<b>Synthetic Portrait Check</b>", cell_style),
                Paragraph(
                    f"State: {_safe_xml(synth_state)}<br/>Risk Label: {_safe_xml(synth_risk)}",
                    cell_style,
                ),
                Paragraph(
                    f"Method: {_safe_xml(synth_method)}<br/>ONNX Executed: {synth_onnx}<br/>Azimuthal Var: {_safe_xml(synth_var_txt)}",
                    cell_style,
                ),
                Paragraph(
                    _safe_xml(synth_exp or "Heuristic 2D FFT spectral indicator only; uncalibrated."),
                    cell_style,
                ),
            ],
            [
                Paragraph("<b>Cross-Document Check</b>", cell_style),
                Paragraph(
                    f"Status: {_safe_xml(cross_status)}<br/>"
                    f"Docs Evaluated: {cross_count if cross_count is not None else '-'}",
                    cell_style,
                ),
                Paragraph("Text Attribute Agreement", cell_style),
                Paragraph(_safe_xml(cross_sum), cell_style),
            ],
        ]

        for idx, d in enumerate(documents):
            f_res = d.get("forensic_result") or {}
            raw_ela = d.get("ela_anomaly_detected") or f_res.get("ela_anomaly_detected")
            if raw_ela is not None:
                ela_norm_label = _format_ela_status(raw_ela)
                ela_score_val = d.get("ela_score", f_res.get("ela_score"))
                aux_rows.append(
                    [
                        Paragraph(f"<b>ELA Forensic ({_safe_xml(d.get('original_filename') or f'doc-{idx+1}')})</b>", cell_style),
                        Paragraph(_safe_xml(ela_norm_label), cell_style),
                        Paragraph(f"Mean ELA: {_safe_xml(_fmt_score(ela_score_val, ''))}", cell_style),
                        Paragraph(
                            "Absence of ELA recompression anomaly indicates no pixel-level artifact detected here; "
                            "does not establish document provenance.",
                            cell_style,
                        ),
                    ]
                )

        story.append(_styled_table(aux_rows, [105, 115, 125, 195]))
        story.append(Spacer(1, 8))

        # ------------------------------------------------------------------
        # 6. LEGACY PILLAR COMPATIBILITY SUMMARY (HISTORICAL PROJECTION)
        # ------------------------------------------------------------------
        story.append(Paragraph("6. LEGACY PILLAR COMPATIBILITY BREAKDOWN", h2_style))
        story.append(
            Paragraph(
                "Note: Legacy pillar weights below are retained solely for backward compatibility with earlier reports "
                "and do NOT represent the active Stage 3 scoring formula (Noise and ORB carry 0.0 weight).",
                section_note_style,
            )
        )
        story.append(Spacer(1, 4))

        pillars = breakdown.get("pillars", []) or []
        pillar_rows = [["PILLAR", "LEGACY WT", "SCORE", "STATUS", "FINDINGS / EVIDENCE"]]
        for p in pillars:
            pillar_rows.append(
                [
                    Paragraph(_safe_xml(p.get("display_name", p.get("name"))), cell_style),
                    Paragraph(f"{int(p.get('weight', 0) * 100)}%", cell_style),
                    Paragraph(f"{p.get('score', 0)}/100", cell_style),
                    Paragraph(_safe_xml(_sanitize_report_text(p.get("status", "INCONCLUSIVE"))), cell_style),
                    Paragraph(_safe_xml(_sanitize_report_text(p.get("evidence", ""))), cell_style),
                ]
            )

        if qr_meta or policy.get("qr_status"):
            q_status = str(qr_meta.get("consistency_status") or policy.get("qr_status") or "NOT_PRESENT")
            q_decoded = qr_meta.get("payload_decoded")
            q_struct = qr_meta.get("structure_valid")
            q_crypto = str(qr_meta.get("cryptographic_verification") or "")
            if q_crypto.upper() == "VERIFIED" and not is_crypto_assured:
                q_crypto = "NOT_SUPPORTED_UNASSURED"
            qr_summary_parts = [f"QR Consistency: {q_status}"]
            if q_decoded is not None:
                qr_summary_parts.append(f"Decoded={'YES' if q_decoded else 'NO'}")
            if q_struct is not None:
                qr_summary_parts.append(f"StructureValid={'YES' if q_struct else 'NO'}")
            if q_crypto:
                qr_summary_parts.append(f"CryptoVerification={q_crypto}")
            pillar_rows.append(
                [
                    Paragraph("QR Payload Telemetry", cell_style),
                    Paragraph("-", cell_style),
                    Paragraph("-", cell_style),
                    Paragraph(_safe_xml(q_status), cell_style),
                    Paragraph(_safe_xml(" | ".join(qr_summary_parts)), cell_style),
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
            mrz_auth = (
                bool(mrz_meta.get("document_authenticity_verified", mrz_policy.get("document_authenticity_verified", False)))
                and is_crypto_assured
            )
            if mrz_det:
                chk_desc = "VALID (NON-CRYPTOGRAPHIC)" if mrz_chk is True else ("INVALID" if mrz_chk is False else "UNKNOWN")
                mrz_row_status = (
                    "VALID_SYNTAX"
                    if (mrz_chk is True and mrz_ocr == "CONSISTENT")
                    else ("MISMATCH" if (mrz_chk is False or mrz_ocr == "MISMATCH") else "INCONCLUSIVE")
                )
                mrz_parts = [
                    f"CheckDigits={chk_desc}",
                    f"OCRMatch={mrz_ocr}",
                    f"DocumentAuthenticity={'CRYPTOGRAPHICALLY_VERIFIED' if mrz_auth else 'NOT_ESTABLISHED'}",
                ]
            else:
                mrz_row_status = "NOT_PRESENT"
                mrz_parts = ["MRZ not present (NOT_PRESENT)."]
            pillar_rows.append(
                [
                    Paragraph("MRZ Syntax Telemetry", cell_style),
                    Paragraph("-", cell_style),
                    Paragraph("-", cell_style),
                    Paragraph(_safe_xml(mrz_row_status), cell_style),
                    Paragraph(_safe_xml(" | ".join(mrz_parts)), cell_style),
                ]
            )

        if len(pillar_rows) > 1:
            story.append(_styled_table(pillar_rows, [115, 45, 48, 92, 240]))
        else:
            story.append(Paragraph("No legacy pillar entries recorded.", body_style))
        story.append(Spacer(1, 8))

        # ------------------------------------------------------------------
        # 7. EVIDENCE INTEGRITY & BLOCKCHAIN RECORDS
        # ------------------------------------------------------------------
        story.append(Paragraph("7. EVIDENCE INTEGRITY & INTERNAL LEDGER RECORDS", h2_style))
        doc_rows = [["DOCUMENT", "TYPE", "SIZE", "SHA-256 HASH", "LEDGER STATUS"]]
        for d in documents:
            sha = str(d.get("sha256_hash", ""))
            sha_trunc = f"{sha[:16]}...{sha[-16:]}" if len(sha) > 32 else sha
            doc_rows.append(
                [
                    Paragraph(_safe_xml(str(d.get("original_filename", "evidence"))[:40]), cell_style),
                    Paragraph(_safe_xml(d.get("doc_type", "UNKNOWN")), cell_style),
                    Paragraph(f"{round((d.get('file_size') or 0) / 1024, 1)} KB", cell_style),
                    Paragraph(_safe_xml(sha_trunc), cell_style),
                    Paragraph("RECORDED (HASH-CHAINED)" if blockchain_records else "RECORDED", cell_style),
                ]
            )

        story.append(_styled_table(doc_rows, [105, 110, 48, 157, 120], valign="MIDDLE"))
        story.append(Spacer(1, 8))

        # ------------------------------------------------------------------
        # 8. CONTRIBUTING RISK FACTORS & REVIEW INDICATORS
        # ------------------------------------------------------------------
        story.append(Paragraph("8. CONTRIBUTING RISK FACTORS & ANOMALIES", h2_style))
        factors = breakdown.get("contributing_factors") or []
        if factors:
            for f in factors:
                story.append(Paragraph(f"• {_safe_xml(_sanitize_report_text(f))}", body_style))
        else:
            if insufficient_usable is True or sufficiency_state in (
                "MISSING_BASELINE_EVIDENCE",
                "INSUFFICIENT_USABLE_EVIDENCE",
                "INCOMPLETE_VERIFICATION_SIGNAL",
                "NO_DOCUMENTS",
            ):
                fallback_msg = (
                    f"No risk factor list populated; evidence sufficiency state ({sufficiency_state}) "
                    "does not provide sufficient usable evidence for identity clearance."
                )
            elif insufficient_assurance is True:
                fallback_msg = (
                    f"No critical contradiction flags listed in contributing factors; available technical signals "
                    f"(sufficiency state: {sufficiency_state}) lack independent cryptographic provenance."
                )
            else:
                fallback_msg = (
                    f"No additional review indicators recorded for sufficiency state ({sufficiency_state}); "
                    "absence of flagged markers does not establish document origin."
                )
            story.append(Paragraph(f"• {_safe_xml(fallback_msg)}", body_style))
        story.append(Spacer(1, 10))

        # ------------------------------------------------------------------
        # 9. PHASE B — EXPLAINABLE SCREENING DECISION
        # ------------------------------------------------------------------
        story.append(Paragraph("9. PHASE B — EXPLAINABLE SCREENING DECISION", h2_style))
        if isinstance(phase_b_decision, dict):
            human_gen = bool(phase_b_decision.get("human_generated", False))
            # Never represent human adjudication/override as cryptographic verification.
            crypto_ver_flag = False if human_gen else bool(phase_b_decision.get("is_cryptographic_verification", False))
            origin_label = "HUMAN-GENERATED (NOT CRYPTOGRAPHIC VERIFICATION)" if human_gen else "AUTOMATED ENGINE"
            dec_rows = [
                ["FIELD", "VALUE"],
                [Paragraph("Effective Decision", cell_style), Paragraph(f"<b>{_safe_xml(phase_b_decision.get('decision'))}</b> ({_safe_xml(phase_b_decision.get('decision_code'))})", cell_style)],
                [Paragraph("Decision Type / Origin", cell_style), Paragraph(_safe_xml(f"{phase_b_decision.get('decision_type')} — {origin_label}"), cell_style)],
                [Paragraph("is_cryptographic_verification", cell_style), Paragraph("TRUE" if crypto_ver_flag else "FALSE", cell_style)],
                [Paragraph("Policy Version / Version", cell_style), Paragraph(_safe_xml(f"{phase_b_decision.get('policy_version')} (v{phase_b_decision.get('version_number')})"), cell_style)],
                [Paragraph("Decision Timestamp", cell_style), Paragraph(_safe_xml(str(phase_b_decision.get("decision_timestamp") or "N/A")), cell_style)],
                [Paragraph("Dual-Control Approval Status", cell_style), Paragraph(_safe_xml(phase_b_decision.get("approval_status") or "NOT_REQUIRED"), cell_style)],
                [
                    Paragraph("Reviewer / Second Reviewer", cell_style),
                    Paragraph(
                        _safe_xml(
                            sanitize_audit_text(
                                f"{phase_b_decision.get('decided_by_name') or 'AUTOMATED_ENGINE'} ({phase_b_decision.get('decided_by_role') or 'SYSTEM'})"
                                + (
                                    f" | 2nd: {phase_b_decision.get('second_reviewer_name')} ({phase_b_decision.get('second_reviewer_role')})"
                                    if phase_b_decision.get("second_reviewer_name")
                                    else ""
                                ),
                                max_len=240,
                            )
                        ),
                        cell_style,
                    ),
                ],
                [
                    Paragraph("Evidence References", cell_style),
                    Paragraph(_safe_xml(", ".join(str(x) for x in (phase_b_decision.get("evidence_refs") or [])[:12]) or "NONE"), cell_style),
                ],
                [
                    Paragraph("Reason / Justification", cell_style),
                    Paragraph(_safe_xml(sanitize_audit_text(str(phase_b_decision.get("decision_reason") or ""), max_len=400)), cell_style),
                ],
            ]
            story.append(_styled_table(dec_rows, [155, 385]))
            if phase_b_history and len(phase_b_history) > 1:
                story.append(Spacer(1, 4))
                hist_rows = [["VER", "TYPE", "OUTCOME", "APPROVAL", "ORIGIN / ACTOR", "TIMESTAMP"]]
                for h_item in phase_b_history[:8]:
                    h_human = bool(h_item.get("human_generated", False))
                    hist_rows.append(
                        [
                            Paragraph(f"v{_safe_xml(h_item.get('version_number'))}", cell_style),
                            Paragraph(_safe_xml(h_item.get("decision_type")), cell_style),
                            Paragraph(_safe_xml(h_item.get("decision")), cell_style),
                            Paragraph(_safe_xml(h_item.get("approval_status") or "NOT_REQUIRED"), cell_style),
                            Paragraph(
                                _safe_xml(
                                    sanitize_audit_text(
                                        f"{'HUMAN (NON-CRYPTO)' if h_human else 'AUTOMATED'} — {h_item.get('decided_by_role') or 'SYSTEM'}",
                                        max_len=80,
                                    )
                                ),
                                cell_style,
                            ),
                            Paragraph(_safe_xml(str(h_item.get("decision_timestamp") or "")[:19]), cell_style),
                        ]
                    )
                story.append(_styled_table(hist_rows, [32, 98, 56, 86, 158, 110]))
        else:
            story.append(Paragraph("<b>LEGACY — NO ASSESSMENT AVAILABLE</b> (Case predates Phase B DecisionEngine.)", body_style))

        story.append(Spacer(1, 10))

        # ------------------------------------------------------------------
        # 10. PHASE C — EVIDENCE-BASED TRUST ASSESSMENT
        # ------------------------------------------------------------------
        story.append(Paragraph("10. PHASE C — EVIDENCE-BASED TRUST ASSESSMENT", h2_style))
        if isinstance(phase_c_assessment, dict):
            cov = phase_c_assessment.get("coverage_summary") or {}
            auth_ok = bool(phase_c_assessment.get("authenticity_verified", False))
            auth_fail = bool(cov.get("authoritative_failure_detected", False))
            conf_val = str(phase_c_assessment.get("confidence_indicator") or "INSUFFICIENT")
            conf_note = (
                f"{conf_val} (confidence in authoritative failure finding, NOT document authenticity)"
                if auth_fail and conf_val.upper() == "HIGH"
                else conf_val
            )
            ta_meta_rows = [
                ["METRIC", "VALUE"],
                [Paragraph("Trust Score (Evidence Support)", cell_style), Paragraph(f"<b>{_safe_xml(_fmt_score(phase_c_assessment.get('trust_score')))}</b> — {_safe_xml(phase_c_assessment.get('score_interpretation'))}", cell_style)],
                [Paragraph("Issuer Authenticity Verified", cell_style), Paragraph("YES (CRYPTOGRAPHIC / AUTHORITATIVE)" if auth_ok else "NO — NOT VERIFIED", cell_style)],
                [Paragraph("Confidence Indicator", cell_style), Paragraph(_safe_xml(conf_note), cell_style)],
                [Paragraph("Verification Coverage / Completeness", cell_style), Paragraph(_safe_xml(f"{_fmt_score(phase_c_assessment.get('verification_coverage'), '%')} / {_fmt_score(phase_c_assessment.get('evidence_completeness'), '%')}"), cell_style)],
                [Paragraph("Policy / Engine Version", cell_style), Paragraph(_safe_xml(f"{phase_c_assessment.get('policy_version')} / {phase_c_assessment.get('engine_version')} (v{phase_c_assessment.get('version_number')})"), cell_style)],
                [Paragraph("Missing Categories", cell_style), Paragraph(_safe_xml(", ".join(cov.get("missing_categories") or []) or "NONE"), cell_style)],
            ]
            story.append(_styled_table(ta_meta_rows, [175, 365]))
            cat_scores = phase_c_assessment.get("category_scores") or {}
            if cat_scores:
                story.append(Spacer(1, 4))
                cat_rows = [["CATEGORY", "PROVISIONAL WT", "STATUS", "EARNED / MAX", "UNVERIFIED NOTE"]]
                for cat_key in (
                    "CRYPTOGRAPHIC_VERIFICATION",
                    "EXTERNAL_VERIFICATION",
                    "DOCUMENT_INTEGRITY",
                    "IDENTITY_CONSISTENCY",
                    "DOCUMENT_STRUCTURE",
                    "IMAGE_FORENSICS",
                    "BIOMETRIC_VERIFICATION",
                ):
                    c_data = cat_scores.get(cat_key)
                    if not isinstance(c_data, dict):
                        continue
                    wt_pct = f"{round(float(c_data.get('weight') or 0) * 100)}%" + (" (PROV)" if c_data.get("provisional_weight") else "")
                    pts = f"{float(c_data.get('points_earned') or 0):.1f} / {float(c_data.get('max_points') or 0):.0f}"
                    cat_rows.append(
                        [
                            Paragraph(_safe_xml(c_data.get("label") or cat_key), cell_style),
                            Paragraph(_safe_xml(wt_pct), cell_style),
                            Paragraph(_safe_xml(c_data.get("status") or "UNKNOWN"), cell_style),
                            Paragraph(_safe_xml(pts), cell_style),
                            Paragraph(_safe_xml(sanitize_audit_text(str(c_data.get("what_remains_unverified") or ""), max_len=160)), cell_style),
                        ]
                    )
                story.append(_styled_table(cat_rows, [118, 62, 78, 62, 220]))
            lims = phase_c_assessment.get("limitations") or []
            if lims:
                story.append(Spacer(1, 3))
                for lim in lims[:8]:
                    story.append(Paragraph(f"• {_safe_xml(sanitize_audit_text(str(lim), max_len=240))}", disclaimer_style))
            story.append(Spacer(1, 3))
            story.append(
                Paragraph(
                    "<b>TRUST SCORE NOTICE:</b> A trust score is an evidence-support indicator and does not independently guarantee document authenticity or identity.",
                    note_style,
                )
            )
        else:
            story.append(Paragraph("<b>LEGACY — NO ASSESSMENT AVAILABLE</b> (Case predates Phase C EvidenceTrustEngine.)", body_style))

        story.append(Spacer(1, 12))

        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#CED4DA"), spaceAfter=6))
        story.append(
            Paragraph(
                "<b>STATUTORY DISCLAIMER:</b> SENTINEL ID provides automated AI-assisted document and biometric risk intelligence. "
                "All scores and classifications are algorithmic assessments designed to support human investigators and officers. "
                "Identity Trust Score is a non-probabilistic technical assessment score and does NOT constitute a calibrated probability, "
                "legal determination of authenticity, statutory certification, or official government database check. "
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
        phase_b_decision: Optional[Dict[str, Any]] = None,
        phase_b_history: Optional[List[Dict[str, Any]]] = None,
        phase_c_assessment: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Builds PDF dossier and persists it encrypted on disk."""
        pdf_bytes = cls.build_report_bytes(
            case_id,
            case_data,
            documents,
            analysis_data,
            blockchain_records,
            phase_b_decision=phase_b_decision,
            phase_b_history=phase_b_history,
            phase_c_assessment=phase_c_assessment,
        )
        target_name = artifact_filename or f"SENTINEL_DOSSIER_{case_id}.pdf"
        return storage_service.save_report_bytes(target_name, pdf_bytes)


pdf_generator = PDFReportGenerator()
