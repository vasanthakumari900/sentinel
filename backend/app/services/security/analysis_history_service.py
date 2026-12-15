import copy
import hashlib
import json
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis_run import CaseAnalysisRun
from app.models.manual_risk_override import ManualRiskOverride

# Higher rank means higher risk. INCONCLUSIVE is distinct from LOW_RISK and review.
RISK_LEVEL_RANK: Dict[str, int] = {
    "LOW_RISK": 1,
    "INCONCLUSIVE": 2,
    "REQUIRES_REVIEW": 3,
    "SUSPICIOUS": 4,
    "HIGH_FRAUD_RISK": 5,
}

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_EVIDENCE_FINGERPRINT_PREFIX = "sentinel-id:evidence:v1\n"
_FACE_BEARING_DOC_TYPES = frozenset(
    {
        "AADHAAR",
        "DRIVING_LICENCE",
        "LIVE_SELFIE",
        "NATIONAL_ID_AADHAAR",
        "OTHER",
        "PAN",
        "PASSPORT",
        "PRIMARY_IDENTITY",
        "TAX_IDENTITY_PAN",
        "UNKNOWN",
        "UNKNOWN / REQUIRES REVIEW",
    }
)


def normalize_risk_level(level: Optional[str]) -> str:
    """Validate a risk label; invalid values must not silently enter case history."""
    normalized = str(level or "").strip().upper()
    if normalized not in RISK_LEVEL_RANK:
        raise ValueError(f"Unsupported risk level: {level!r}")
    return normalized


def risk_rank(level: Optional[str]) -> int:
    """Return the ordered rank of a known risk level; reject unknown values."""
    return RISK_LEVEL_RANK[normalize_risk_level(level)]


def strongest_assessment(
    assessments: Iterable[Tuple[Optional[str], Optional[float]]],
) -> Tuple[Optional[str], Optional[float]]:
    """Select the highest risk and conservatively retain its least-trusting score."""
    strongest_level: Optional[str] = None
    strongest_rank = -1
    strongest_scores: List[Optional[float]] = []
    for level, score in assessments:
        if level is None:
            continue
        normalized = normalize_risk_level(level)
        rank = RISK_LEVEL_RANK[normalized]
        if rank > strongest_rank:
            strongest_level = normalized
            strongest_rank = rank
            strongest_scores = [score]
        elif rank == strongest_rank:
            strongest_scores.append(score)

    if strongest_level is None or any(score is None for score in strongest_scores):
        return strongest_level, None
    return strongest_level, min(float(score) for score in strongest_scores if score is not None)


def case_has_prior_assessment(
    *,
    risk_level: Optional[str],
    trust_score: Optional[float],
    case_status: Optional[str],
    has_analysis_history: bool,
) -> bool:
    """Distinguish a genuinely unprocessed case from a persisted risk projection."""
    if has_analysis_history or trust_score is not None or str(case_status or "").upper() == "COMPLETED":
        return True
    if risk_level is None:
        return False
    return normalize_risk_level(risk_level) != "INCONCLUSIVE"


def is_face_bearing_document_type(doc_type: Optional[str]) -> bool:
    return str(doc_type or "").strip().upper() in _FACE_BEARING_DOC_TYPES


def build_evidence_fingerprint(
    documents: Iterable[Any],
    *,
    biometric_document_ids: Iterable[str] = (),
) -> Tuple[str, List[Dict[str, str]], List[str], int]:
    """Build a canonical manifest without face-bearing or face-compared evidence.

    Known portrait-bearing identity types and documents actually sent to facial
    comparison are excluded before their IDs or hashes are read. Reordering
    documents does not change the manifest or fingerprint.
    """
    biometric_ids = {str(document_id) for document_id in biometric_document_ids}
    pairs: List[Tuple[str, str]] = []
    seen_ids = set()
    for doc in documents:
        if bool(doc.get("is_deleted", False) if isinstance(doc, dict) else getattr(doc, "is_deleted", False)):
            continue
        doc_type = doc.get("doc_type") if isinstance(doc, dict) else getattr(doc, "doc_type", "")
        if is_face_bearing_document_type(doc_type):
            continue
        doc_id_value = doc.get("document_id") if isinstance(doc, dict) else getattr(doc, "document_id", "")
        doc_id = str(doc_id_value or "")
        if doc_id and doc_id in biometric_ids:
            continue
        if not doc_id:
            raise ValueError("Active non-biometric evidence is missing its document identity.")
        if doc_id in seen_ids:
            raise ValueError("Duplicate document identity in evidence set.")
        seen_ids.add(doc_id)
        digest_value = doc.get("sha256_hash") if isinstance(doc, dict) else getattr(doc, "sha256_hash", "")
        digest = str(digest_value or "").strip().lower()
        if not _SHA256_RE.fullmatch(digest):
            raise ValueError(f"Evidence document {doc_id} has an invalid SHA-256 digest.")
        pairs.append((doc_id, digest))
    pairs.sort(key=lambda item: item[0])

    manifest = [{"document_id": doc_id, "sha256_hash": digest} for doc_id, digest in pairs]
    doc_ids = [doc_id for doc_id, _ in pairs]
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    fingerprint = hashlib.sha256(
        (_EVIDENCE_FINGERPRINT_PREFIX + canonical).encode("utf-8")
    ).hexdigest()
    return fingerprint, manifest, doc_ids, len(doc_ids)


def compare_evidence_manifests(
    previous_manifest: Optional[Any],
    current_manifest: List[Dict[str, str]],
) -> Dict[str, Any]:
    """Compare persisted non-biometric manifests by document ID and content hash."""
    if isinstance(previous_manifest, str):
        try:
            previous_manifest = json.loads(previous_manifest)
        except (TypeError, ValueError):
            previous_manifest = None

    if not isinstance(previous_manifest, list):
        return {
            "identity_available": False,
            "added": [],
            "removed": [],
            "changed": [],
        }

    previous: Dict[str, str] = {}
    for item in previous_manifest:
        if not isinstance(item, dict):
            return {"identity_available": False, "added": [], "removed": [], "changed": []}
        doc_id = str(item.get("document_id") or "")
        digest = str(item.get("sha256_hash") or "").lower()
        if not doc_id or not _SHA256_RE.fullmatch(digest) or doc_id in previous:
            return {"identity_available": False, "added": [], "removed": [], "changed": []}
        previous[doc_id] = digest

    current = {item["document_id"]: item["sha256_hash"] for item in current_manifest}
    previous_ids = set(previous)
    current_ids = set(current)
    return {
        "identity_available": True,
        "added": sorted(current_ids - previous_ids),
        "removed": sorted(previous_ids - current_ids),
        "changed": sorted(
            doc_id
            for doc_id in previous_ids.intersection(current_ids)
            if previous[doc_id] != current[doc_id]
        ),
    }


def apply_effective_risk(
    candidate_breakdown: Dict[str, Any],
    *,
    candidate_risk_level: str,
    candidate_trust_score: Optional[float],
    effective_risk_level: str,
    effective_trust_score: Optional[float],
) -> Dict[str, Any]:
    """Keep the displayed projection consistent while retaining the candidate assessment."""
    breakdown = copy.deepcopy(candidate_breakdown)
    breakdown["candidate_assessment"] = {
        "risk_level": candidate_risk_level,
        "trust_score": candidate_trust_score,
    }
    breakdown["risk_level"] = effective_risk_level
    breakdown["final_trust_score"] = effective_trust_score
    breakdown["identity_trust_score"] = effective_trust_score
    dimensions = breakdown.get("score_dimensions")
    if isinstance(dimensions, dict):
        dimensions["identity_trust_score"] = effective_trust_score
    return breakdown


def evaluate_downgrade_block(
    *,
    previous_risk_level: Optional[str],
    previous_evidence_manifest: Optional[Any],
    new_risk_level: Optional[str],
    new_evidence_manifest: List[Dict[str, str]],
) -> Tuple[bool, Optional[str], Dict[str, Any]]:
    """Block every automatic reduction from an established effective risk.

    Identity differences explain the change; they are not required for blocking.
    This keeps risk sticky even when a prior manifest is unavailable or biometric
    evidence is deliberately excluded from persistent identity history.
    """
    candidate_level = normalize_risk_level(new_risk_level)
    previous_level = (
        normalize_risk_level(previous_risk_level) if previous_risk_level is not None else None
    )
    evidence_change = compare_evidence_manifests(previous_evidence_manifest, new_evidence_manifest)
    if previous_level is None:
        return False, None, evidence_change

    lower_risk = risk_rank(candidate_level) < risk_rank(previous_level)
    if not lower_risk:
        return False, None, evidence_change

    if not evidence_change["identity_available"]:
        evidence_summary = "prior evidence identity is unavailable"
    else:
        changes = []
        if evidence_change["removed"]:
            changes.append(f"{len(evidence_change['removed'])} item(s) removed")
        if evidence_change["added"]:
            changes.append(f"{len(evidence_change['added'])} item(s) added")
        if evidence_change["changed"]:
            changes.append(f"{len(evidence_change['changed'])} item(s) replaced")
        evidence_summary = ", ".join(changes) if changes else "evidence identity is unchanged"

    reason = (
        f"Risk downgrade blocked: {evidence_summary}; the candidate risk "
        f"({candidate_level}) is lower than the retained case risk "
        f"({previous_level}). An authorized human override is required."
    )
    return True, reason, evidence_change


async def strongest_prior_assessment(
    db: AsyncSession,
    case_id: str,
    after: Optional[datetime] = None,
) -> Tuple[Optional[str], Optional[float]]:
    """Return the strongest run assessment after the latest approved human baseline."""
    stmt = (
        select(
            CaseAnalysisRun.risk_level,
            CaseAnalysisRun.trust_score,
            CaseAnalysisRun.effective_risk_level,
            CaseAnalysisRun.effective_trust_score,
        )
        .where(CaseAnalysisRun.case_id == case_id)
        .order_by(CaseAnalysisRun.run_number.asc())
    )
    if after is not None:
        stmt = stmt.where(CaseAnalysisRun.created_at > after)
    result = await db.execute(stmt)
    assessments = []
    for candidate_level, candidate_score, effective_level, effective_score in result.all():
        assessments.extend(
            (
                (candidate_level, candidate_score),
                (effective_level, effective_score),
            )
        )
    return strongest_assessment(assessments)


async def latest_approved_manual_override(
    db: AsyncSession,
    case_id: str,
) -> Optional[ManualRiskOverride]:
    result = await db.execute(
        select(ManualRiskOverride)
        .where(
            ManualRiskOverride.case_id == case_id,
            ManualRiskOverride.status == "APPROVED",
            ManualRiskOverride.decided_at.isnot(None),
        )
        .order_by(ManualRiskOverride.decided_at.desc())
        .limit(1)
    )
    return result.scalars().first()


async def next_run_number(db: AsyncSession, case_id: str) -> int:
    """Return the next append-only run number for a case."""
    result = await db.execute(
        select(CaseAnalysisRun.run_number)
        .where(CaseAnalysisRun.case_id == case_id)
        .order_by(CaseAnalysisRun.run_number.desc())
        .limit(1)
    )
    latest = result.scalar()
    return int(latest or 0) + 1


async def latest_run(db: AsyncSession, case_id: str) -> Optional[CaseAnalysisRun]:
    result = await db.execute(
        select(CaseAnalysisRun)
        .where(CaseAnalysisRun.case_id == case_id)
        .order_by(CaseAnalysisRun.run_number.desc())
        .limit(1)
    )
    return result.scalars().first()


async def scrub_case_analysis_runs(db: AsyncSession, case_id: str) -> int:
    """Remove biometric references from all stored runs after consent withdrawal.

    Risk summaries stay intact. Only the biometric reference flag is cleared and
    the scrub state changes, so the audit trail remains readable.
    """
    res = await db.execute(
        update(CaseAnalysisRun)
        .where(CaseAnalysisRun.case_id == case_id)
        .values(contains_biometric_reference=False, biometric_scrub_state="BIOMETRIC_SCRUBBED")
    )
    return int(res.rowcount or 0)
