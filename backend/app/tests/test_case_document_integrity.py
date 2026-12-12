import io
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import cv2
import numpy as np
import pytest
from pydantic import ValidationError
from sqlalchemy import select, text
from app.core.config import settings
from app.models.analysis import CaseAnalysis
from app.models.case import ScreeningCase
from app.models.document import Document
from app.schemas.case import CaseResponse, DocumentResponse
from app.services.security.retention_service import retention_service


def _make_sample_png_bytes(label: str) -> bytes:
    img = np.ones((220, 360, 3), dtype=np.uint8) * 245
    cv2.putText(img, label, (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


@pytest.mark.asyncio
async def test_case_document_filtering_counts_holds_rbac_and_historical_preservation(
    client, admin_headers, db_session, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    # Create isolated users to verify ownership & RBAC remain intact
    inv_pw = f"Inv4B5B!{secrets.token_hex(6)}9A"
    other_pw = f"Oth4B5B!{secrets.token_hex(6)}9A"
    vo_pw = f"Vo4B5B!{secrets.token_hex(6)}9A"
    for name, email, pw, role in (
        ("Owner Inv", "inv_4b5b@sentinel.gov.in", inv_pw, "INVESTIGATOR"),
        ("Other Inv", "other_4b5b@sentinel.gov.in", other_pw, "INVESTIGATOR"),
        ("Verifier Officer", "vo_4b5b@sentinel.gov.in", vo_pw, "VERIFICATION_OFFICER"),
    ):
        reg = await client.post(
            "/api/v1/auth/register",
            json={"name": name, "email": email, "password": pw, "role": role},
            headers=admin_headers,
        )
        assert reg.status_code == 200

    inv_tok = (
        await client.post("/api/v1/auth/login", json={"email": "inv_4b5b@sentinel.gov.in", "password": inv_pw})
    ).json()["access_token"]
    other_tok = (
        await client.post("/api/v1/auth/login", json={"email": "other_4b5b@sentinel.gov.in", "password": other_pw})
    ).json()["access_token"]
    vo_tok = (
        await client.post("/api/v1/auth/login", json={"email": "vo_4b5b@sentinel.gov.in", "password": vo_pw})
    ).json()["access_token"]

    inv_hdr = {"Authorization": f"Bearer {inv_tok}"}
    other_hdr = {"Authorization": f"Bearer {other_tok}"}
    vo_hdr = {"Authorization": f"Bearer {vo_tok}"}

    baseline_summary = (await client.get("/api/v1/analytics/summary", headers=inv_hdr)).json()
    assert baseline_summary["total_documents"] == 0

    # 1. Active documents appear in case responses and match analytics active count
    created_cases: list[str] = []
    try:
        case_res = await client.post(
            "/api/v1/cases",
            json={"title": "Mixed Active Deleted Case"},
            headers=inv_hdr,
        )
        assert case_res.status_code == 200
        case_id = case_res.json()["case_id"]
        created_cases.append(case_id)

        up1 = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("active_id.png", io.BytesIO(_make_sample_png_bytes("PAN: ABCDE1234F")), "image/png")},
            headers=inv_hdr,
        )
        assert up1.status_code == 200
        active_doc_id = up1.json()["document_id"]

        up2 = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "SUPPORTING_DOCUMENT"},
            files={"file": ("expired_id.png", io.BytesIO(_make_sample_png_bytes("DOC TWO SUPPORTING")), "image/png")},
            headers=inv_hdr,
        )
        assert up2.status_code == 200
        expired_doc_id = up2.json()["document_id"]

        proc = await client.post(f"/api/v1/screening/process/{case_id}", headers=inv_hdr)
        assert proc.status_code == 200
        proc_body = proc.json()
        assert len(proc_body["documents"]) == 2
        assert proc_body["active_document_count"] == 2
        assert proc_body["deleted_document_count"] == 0

        summary_active = (await client.get("/api/v1/analytics/summary", headers=inv_hdr)).json()
        assert summary_active["total_documents"] == 2

        # 5. Legal hold blocks deletion of held document while expired non-held doc is purged
        hold_doc_res = await client.post(
            f"/api/v1/retention/documents/{active_doc_id}/legal-hold",
            json={"hold": True, "reason": "Preserve primary ID"},
            headers=admin_headers,
        )
        assert hold_doc_res.status_code == 200
        assert (await client.delete(f"/api/v1/cases/{case_id}", headers=inv_hdr)).status_code == 423

        # Expire BOTH documents; only expired_doc_id (not under legal hold) should soft-delete
        past = datetime.now(timezone.utc) - timedelta(days=2)
        for did in (active_doc_id, expired_doc_id):
            row = (await db_session.execute(select(Document).where(Document.document_id == did))).scalars().first()
            row.expires_at = past
        await db_session.commit()

        purge_res = await retention_service.run_purge_cycle(db_session, dry_run=False, actor_user=None)
        assert any(d["document_id"] == expired_doc_id for d in purge_res["deleted_documents"])
        assert any(d["document_id"] == active_doc_id for d in purge_res["skipped_legal_hold_documents"])

        # Database record is NOT physically deleted; soft-delete tombstone & audit trail preserved
        raw_expired = (
            await db_session.execute(
                text("SELECT is_deleted, original_filename FROM documents WHERE document_id = :d"),
                {"d": expired_doc_id},
            )
        ).first()
        assert raw_expired is not None
        assert bool(raw_expired[0]) is True
        assert raw_expired[1] == "[DELETED]"

        # 3 & 4. Mixed case: GET /cases and GET /cases/{id} exclude deleted doc; active doc count reconciles
        detail_mixed = await client.get(f"/api/v1/cases/{case_id}", headers=inv_hdr)
        assert detail_mixed.status_code == 200
        mixed_json = detail_mixed.json()
        assert [d["document_id"] for d in mixed_json["documents"]] == [active_doc_id]
        assert mixed_json["active_document_count"] == 1
        assert mixed_json["deleted_document_count"] == 1

        list_mixed = await client.get("/api/v1/cases", headers=inv_hdr)
        assert list_mixed.status_code == 200
        listed_case = next(c for c in list_mixed.json() if c["case_id"] == case_id)
        assert [d["document_id"] for d in listed_case["documents"]] == [active_doc_id]
        assert listed_case["active_document_count"] == 1
        assert listed_case["deleted_document_count"] == 1

        summary_mixed = (await client.get("/api/v1/analytics/summary", headers=inv_hdr)).json()
        assert summary_mixed["total_documents"] == 1
        assert sum(len(c["documents"]) for c in list_mixed.json()) == summary_mixed["total_documents"]

        assert (await client.get(f"/api/v1/documents/{expired_doc_id}/file", headers=inv_hdr)).status_code == 410
        assert (await client.get(f"/api/v1/documents/{active_doc_id}/file", headers=inv_hdr)).status_code == 200

        # Report generation remains functional with active doc and skips soft-deleted doc
        report_mixed = await client.get(f"/api/v1/reports/{case_id}/download", headers=inv_hdr)
        assert report_mixed.status_code == 200
        assert report_mixed.content.startswith(b"%PDF")

        # Re-processing mixed case processes active doc only and CaseResponse shows only active doc
        reproc = await client.post(f"/api/v1/screening/process/{case_id}", headers=inv_hdr)
        assert reproc.status_code == 200
        assert [d["document_id"] for d in reproc.json()["documents"]] == [active_doc_id]
        assert reproc.json()["deleted_document_count"] == 1

        # 6. Unauthorized users cannot access case list entry, detail, or documents
        other_list = await client.get("/api/v1/cases", headers=other_hdr)
        assert other_list.status_code == 200
        assert all(c["case_id"] != case_id for c in other_list.json())
        assert (await client.get(f"/api/v1/cases/{case_id}", headers=other_hdr)).status_code == 403
        assert (await client.get(f"/api/v1/cases/{case_id}", headers=vo_hdr)).status_code == 403
        assert (await client.get(f"/api/v1/documents/{active_doc_id}/file", headers=vo_hdr)).status_code == 403
        assert (await client.get(f"/api/v1/reports/{case_id}/download", headers=other_hdr)).status_code == 403

        # 2 & 7. Soft-delete remaining document after releasing hold; deleted doc excluded while historical case remains readable
        rel_res = await client.post(
            f"/api/v1/retention/documents/{active_doc_id}/legal-hold",
            json={"hold": False, "reason": "Hold cleared for retention test"},
            headers=admin_headers,
        )
        assert rel_res.status_code == 200
        db_session.expire_all()

        # Preserve a separate historical case analysis check with soft-deleted document before scrubbing
        analysis_row = (
            await db_session.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == case_id))
        ).scalars().first()
        assert analysis_row is not None

        purge_all = await retention_service.run_purge_cycle(db_session, dry_run=False, actor_user=None)
        assert any(d["document_id"] == active_doc_id for d in purge_all["deleted_documents"])

        detail_all_deleted = await client.get(f"/api/v1/cases/{case_id}", headers=inv_hdr)
        assert detail_all_deleted.status_code == 200
        deleted_json = detail_all_deleted.json()
        assert deleted_json["documents"] == []
        assert deleted_json["active_document_count"] == 0
        assert deleted_json["deleted_document_count"] == 2
        assert deleted_json["analysis"] is not None
        assert deleted_json["final_risk_level"] == mixed_json["final_risk_level"]
        assert deleted_json["trust_score"] == mixed_json["trust_score"]

        list_all_deleted = await client.get("/api/v1/cases", headers=inv_hdr)
        assert list_all_deleted.status_code == 200
        listed_deleted = next(c for c in list_all_deleted.json() if c["case_id"] == case_id)
        assert listed_deleted["documents"] == []
        assert listed_deleted["active_document_count"] == 0
        assert listed_deleted["deleted_document_count"] == 2

        summary_after = (await client.get("/api/v1/analytics/summary", headers=inv_hdr)).json()
        assert summary_after["total_documents"] == 0

        assert (await client.get(f"/api/v1/documents/{active_doc_id}/file", headers=inv_hdr)).status_code == 410
        assert (await client.get("/api/v1/audit/verify-chain", headers=admin_headers)).json()["valid"] is True

        # Historical case with soft-deleted document keeps prior CaseAnalysis metrics accessible
        hist_case = await client.post("/api/v1/cases", json={"title": "Historical Partial Purge"}, headers=inv_hdr)
        assert hist_case.status_code == 200
        hist_id = hist_case.json()["case_id"]
        created_cases.append(hist_id)
        h_up = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": hist_id, "doc_type": "PASSPORT"},
            files={"file": ("hist_pass.png", io.BytesIO(_make_sample_png_bytes("PASSPORT P1234567")), "image/png")},
            headers=inv_hdr,
        )
        assert h_up.status_code == 200
        hist_doc_id = h_up.json()["document_id"]
        hist_row = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == hist_id))).scalars().first()
        hist_row.status = "COMPLETED"
        hist_row.trust_score = 72.0
        hist_row.final_risk_level = "REQUIRES_REVIEW"
        db_session.add(
            CaseAnalysis(
                case_id=hist_id,
                face_analysis={"match_status": "SINGLE_FACE_ISOLATED"},
                qr_mrz_analysis={"mrz_analysis": {"mrz_detected": False}},
                cross_document_analysis={"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
                synthetic_media_analysis={"synthetic_risk": "LOW", "analysis_state": "EXECUTED"},
                risk_breakdown={"risk_level": "REQUIRES_REVIEW", "final_trust_score": 72.0},
                trust_score=72.0,
                final_risk_level="REQUIRES_REVIEW",
            )
        )
        hist_doc = (await db_session.execute(select(Document).where(Document.document_id == hist_doc_id))).scalars().first()
        hist_doc.is_deleted = True
        hist_doc.deleted_at = datetime.now(timezone.utc)
        hist_doc.original_filename = "[DELETED]"
        await db_session.commit()

        hist_res = await client.get(f"/api/v1/cases/{hist_id}", headers=inv_hdr)
        assert hist_res.status_code == 200
        hist_payload = hist_res.json()
        assert hist_payload["documents"] == []
        assert hist_payload["deleted_document_count"] == 1
        assert hist_payload["trust_score"] == 72.0
        assert hist_payload["final_risk_level"] == "REQUIRES_REVIEW"
        assert hist_payload["analysis"]["trust_score"] == 72.0
        assert hist_payload["analysis"]["final_risk_level"] == "REQUIRES_REVIEW"
        assert hist_payload["analysis"]["synthetic_media_analysis"]["synthetic_risk"] == "LOW"

        # FastAPI JSON round-trip preserves filtered deleted_document_count
        rt_mixed = CaseResponse.model_validate(mixed_json)
        assert [d.document_id for d in rt_mixed.documents] == [active_doc_id]
        assert rt_mixed.active_document_count == 1
        assert rt_mixed.deleted_document_count == 1
        rt_deleted = CaseResponse.model_validate(deleted_json)
        assert rt_deleted.documents == []
        assert rt_deleted.active_document_count == 0
        assert rt_deleted.deleted_document_count == 2
    finally:
        for cid in created_cases:
            await db_session.execute(
                text("UPDATE documents SET legal_hold = 0 WHERE case_id = :cid"),
                {"cid": cid},
            )
            await db_session.execute(
                text("UPDATE cases SET legal_hold = 0 WHERE case_id = :cid"),
                {"cid": cid},
            )
            await db_session.commit()
            await client.delete(f"/api/v1/cases/{cid}", headers=admin_headers)


def _sample_case_payload(documents):
    now = datetime.now(timezone.utc)
    return {
        "case_id": "CAS-UNIT01",
        "title": "Synthetic Review Case",
        "created_by": "USR-1",
        "assigned_to": None,
        "status": "COMPLETED",
        "final_risk_level": "REQUIRES_REVIEW",
        "trust_score": 68.0,
        "summary_notes": None,
        "biometric_consent_granted": False,
        "biometric_consent_at": None,
        "legal_hold": False,
        "legal_hold_reason": None,
        "legal_hold_at": None,
        "retention_expires_at": None,
        "created_at": now,
        "updated_at": now,
        "documents": documents,
        "analysis": None,
    }


def _sample_doc_dict(doc_id: str, **extra):
    now = datetime.now(timezone.utc)
    doc = {
        "document_id": doc_id,
        "case_id": "CAS-UNIT01",
        "original_filename": f"{doc_id}.png",
        "mime_type": "image/png",
        "file_size": 128,
        "sha256_hash": "a" * 64,
        "encryption_key_id": "k1",
        "doc_type": "PAN",
        "processing_status": "COMPLETED",
        "upload_timestamp": now,
    }
    doc.update(extra)
    return doc


def test_case_response_is_deleted_strict_boolean_and_null_handling():
    # Missing, boolean False/True, and serialized string representations ("true"/"false", "1"/"0")
    payload = _sample_case_payload(
        [
            _sample_doc_dict("doc-missing"),
            _sample_doc_dict("doc-bool-false", is_deleted=False),
            _sample_doc_dict("doc-bool-true", is_deleted=True),
            _sample_doc_dict("doc-str-false", is_deleted=" FALSE "),
            _sample_doc_dict("doc-str-true", is_deleted="true"),
            _sample_doc_dict("doc-str-zero", is_deleted="0"),
            _sample_doc_dict("doc-str-one", is_deleted="1"),
        ]
    )
    parsed = CaseResponse.model_validate(payload)
    assert [d.document_id for d in parsed.documents] == [
        "doc-missing",
        "doc-bool-false",
        "doc-str-false",
        "doc-str-zero",
    ]
    assert all(d.is_deleted is False for d in parsed.documents)
    assert parsed.active_document_count == 4
    assert parsed.deleted_document_count == 3
    assert DocumentResponse.model_validate(_sample_doc_dict("doc-direct-false", is_deleted="false")).is_deleted is False
    assert DocumentResponse.model_validate(_sample_doc_dict("doc-direct-true", is_deleted="true")).is_deleted is True

    # Unknown / null deletion status fails closed instead of silently exposing or counting as deleted
    with pytest.raises(ValidationError):
        CaseResponse.model_validate(_sample_case_payload([_sample_doc_dict("doc-null", is_deleted=None)]))

    with pytest.raises(ValidationError):
        DocumentResponse.model_validate(_sample_doc_dict("doc-null-direct", is_deleted=None))

    orm_null_doc = SimpleNamespace(**_sample_doc_dict("doc-orm-null", is_deleted=None))
    orm_null_case = SimpleNamespace(**{**_sample_case_payload([orm_null_doc])})
    with pytest.raises(ValidationError):
        CaseResponse.model_validate(orm_null_case)

    # Invalid strings and non-0/1 numerics are rejected rather than misclassified
    for bad_val in ("unknown", "", "maybe", 2, 1.5):
        with pytest.raises(ValidationError):
            CaseResponse.model_validate(_sample_case_payload([_sample_doc_dict("doc-bad", is_deleted=bad_val)]))
        with pytest.raises(ValidationError):
            DocumentResponse.model_validate(_sample_doc_dict("doc-bad-direct", is_deleted=bad_val))


def test_case_response_roundtrip_stale_counts_and_orm_immutability():
    now = datetime.now(timezone.utc)
    orm_case = ScreeningCase(
        case_id="CAS-ORM01",
        title="ORM Integrity Case",
        created_by="USR-1",
        status="COMPLETED",
        final_risk_level="REQUIRES_REVIEW",
        trust_score=61.5,
        biometric_consent_granted=False,
        legal_hold=False,
        created_at=now,
        updated_at=now,
        documents=[
            Document(
                document_id="orm-active-1",
                case_id="CAS-ORM01",
                original_filename="active1.png",
                storage_path="/tmp/a1",
                mime_type="image/png",
                file_size=100,
                sha256_hash="b" * 64,
                doc_type="PAN",
                processing_status="COMPLETED",
                upload_timestamp=now,
                legal_hold=False,
                is_deleted=False,
            ),
            Document(
                document_id="orm-deleted-1",
                case_id="CAS-ORM01",
                original_filename="[DELETED]",
                storage_path="",
                mime_type="image/png",
                file_size=100,
                sha256_hash="c" * 64,
                doc_type="AADHAAR",
                processing_status="DELETED",
                upload_timestamp=now,
                legal_hold=False,
                is_deleted=True,
                deleted_at=now,
            ),
            Document(
                document_id="orm-active-2",
                case_id="CAS-ORM01",
                original_filename="active2.png",
                storage_path="/tmp/a2",
                mime_type="image/png",
                file_size=100,
                sha256_hash="d" * 64,
                doc_type="PASSPORT",
                processing_status="COMPLETED",
                upload_timestamp=now,
                legal_hold=False,
                is_deleted=False,
            ),
        ],
    )

    first = CaseResponse.model_validate(orm_case)
    assert [d.document_id for d in first.documents] == ["orm-active-1", "orm-active-2"]
    assert first.active_document_count == 2
    assert first.deleted_document_count == 1

    # ORM relationship collection remains intact and unmutated
    assert len(orm_case.documents) == 3
    assert [d.document_id for d in orm_case.documents] == ["orm-active-1", "orm-deleted-1", "orm-active-2"]

    # Round-trip dict and model re-validation preserve deleted_document_count > 0
    rt_dict = CaseResponse.model_validate(first.model_dump())
    assert [d.document_id for d in rt_dict.documents] == ["orm-active-1", "orm-active-2"]
    assert rt_dict.active_document_count == 2
    assert rt_dict.deleted_document_count == 1

    rt_model = CaseResponse.model_validate(first)
    assert rt_model.active_document_count == 2
    assert rt_model.deleted_document_count == 1

    # All-deleted filtered CaseResponse also survives dict round-trip
    all_del_dump = {
        **_sample_case_payload([]),
        "active_document_count": 99,  # stale count must be corrected to len(documents) == 0
        "deleted_document_count": 2,
    }
    all_del_rt = CaseResponse.model_validate(all_del_dump)
    assert all_del_rt.documents == []
    assert all_del_rt.active_document_count == 0
    assert all_del_rt.deleted_document_count == 2

    # When raw deleted documents are present, stale client-provided counts are overridden
    for stale_deleted in (0, 99, None):
        unfiltered = {
            **_sample_case_payload(
                [
                    _sample_doc_dict("raw-active", is_deleted=False),
                    _sample_doc_dict("raw-del-1", is_deleted=True),
                    _sample_doc_dict("raw-del-2", is_deleted=True),
                ]
            ),
            "active_document_count": 10,
            "deleted_document_count": stale_deleted,
        }
        revalidated = CaseResponse.model_validate(unfiltered)
        assert [d.document_id for d in revalidated.documents] == ["raw-active"]
        assert revalidated.active_document_count == 1
        assert revalidated.deleted_document_count == 2

    # Invalid count values on filtered dicts fail validation cleanly
    for bad_count in (-1, None, True, "bad"):
        with pytest.raises(ValidationError):
            CaseResponse.model_validate({**_sample_case_payload([]), "deleted_document_count": bad_count})
