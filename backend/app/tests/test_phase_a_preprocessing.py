"""Phase A tests: document boundary detection, perspective warp, deskew, classification & RBAC."""
import hashlib
import io
import os
import sys

import cv2
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ["ENVIRONMENT"] = "test"
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings  # noqa: E402
from app.core.security import create_access_token, get_password_hash  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.services.ai.document_classifier import document_classifier  # noqa: E402
from app.services.ai.document_preprocessor import preprocessor  # noqa: E402


def _make_perspective_card_scene() -> np.ndarray:
    """Draws a tilted white rectangular card with simulated text lines on a dark background."""
    canvas = np.full((700, 1000, 3), 25, dtype=np.uint8)
    src_card = np.full((400, 640, 3), 240, dtype=np.uint8)
    for y in range(60, 340, 36):
        cv2.line(src_card, (45, y), (595, y), (30, 30, 30), 6)
    cv2.rectangle(src_card, (40, 40), (160, 180), (60, 80, 120), -1)

    src_pts = np.array([[0, 0], [639, 0], [639, 399], [0, 399]], dtype=np.float32)
    dst_pts = np.array([[180, 110], [820, 165], [785, 560], [135, 515]], dtype=np.float32)
    mat = cv2.getPerspectiveTransform(src_pts, dst_pts)
    warped = cv2.warpPerspective(src_card, mat, (1000, 700))
    mask = np.zeros((700, 1000), dtype=np.uint8)
    cv2.fillConvexPoly(mask, dst_pts.astype(np.int32), 255)
    canvas[mask > 0] = warped[mask > 0]
    return canvas


def _make_skewed_text_image(angle_deg: float = 8.0) -> np.ndarray:
    img = np.full((600, 900, 3), 245, dtype=np.uint8)
    for y in range(100, 500, 40):
        cv2.line(img, (120, y), (780, y), (20, 20, 20), 5)
    center = (450.0, 300.0)
    rot = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    return cv2.warpAffine(img, rot, (900, 600), borderValue=(245, 245, 245))


def _encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


# ---------------------------------------------------------------------------
# 1. Preprocessing & OpenCV geometry tests
# ---------------------------------------------------------------------------

def test_perspective_detection_and_transform_on_tilted_card():
    scene = _make_perspective_card_scene()
    boundary = preprocessor.detect_document_boundary(scene)
    assert boundary["boundary_detected"] is True
    assert len(boundary["ordered_corners"]) == 4
    assert boundary["confidence"] >= 0.45
    assert boundary["boundary_confidence_type"] == "GEOMETRIC_HEURISTIC_UNCALIBRATED"

    processed, meta = preprocessor.preprocess_document(scene, allow_transform=True)
    assert meta["perspective_correction_applied"] is True
    assert meta["perspective_correction_status"] == "APPLIED"
    assert meta["original_bytes_modified"] is False
    ph, pw = processed.shape[:2]
    assert pw >= 300 and ph >= 200
    assert processed.shape[:2] != scene.shape[:2]


def test_skew_detection_and_deskew_correction():
    skewed = _make_skewed_text_image(angle_deg=9.0)
    deskewed, info = preprocessor.estimate_and_correct_skew(skewed)
    assert info["deskew_applied"] is True
    assert abs(info["deskew_angle_deg"]) >= 3.0
    assert deskewed.shape[0] >= skewed.shape[0] or deskewed.shape[1] >= skewed.shape[1]


def test_rotated_90deg_image_handled_without_crash():
    base = _make_skewed_text_image(angle_deg=0.0)
    rot90 = cv2.rotate(base, cv2.ROTATE_90_CLOCKWISE)
    out, meta = preprocessor.preprocess_document(rot90, allow_transform=True)
    assert out is not None and out.size > 0
    assert meta["status"] in ("COMPLETED", "DEGRADED")
    assert "180-degree" in meta["coarse_orientation_note"]


def test_blank_image_quality_and_skip():
    blank = np.full((600, 900, 3), 255, dtype=np.uint8)
    out, meta = preprocessor.preprocess_document(blank, allow_transform=True)
    assert meta["quality_original"]["is_blank_or_uniform"] is True
    assert meta["quality_original"]["quality_status"] == "BLANK_OR_UNIFORM"
    assert meta["perspective_correction_status"] == "SKIPPED_BLANK_IMAGE"
    assert meta["deskew_applied"] is False
    assert len(meta["warnings"]) >= 1
    assert out.shape == blank.shape


def test_blurred_and_low_resolution_images_flagged():
    sharp = _make_skewed_text_image(angle_deg=0.0)
    blurred = cv2.GaussianBlur(sharp, (31, 31), 10)
    _, blur_meta = preprocessor.preprocess_document(blurred, allow_transform=True)
    assert blur_meta["quality_original"]["is_blurry"] is True
    assert any("blur" in w.lower() for w in blur_meta["warnings"])

    low_res = np.full((240, 320, 3), 200, dtype=np.uint8)
    cv2.putText(low_res, "ID CARD", (30, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2)
    _, low_meta = preprocessor.preprocess_document(low_res, allow_transform=True)
    assert low_meta["quality_original"]["low_resolution"] is True
    assert low_meta["quality_original"]["quality_status"] == "LOW_RESOLUTION"
    assert any("low resolution" in w.lower() for w in low_meta["warnings"])


def test_invalid_and_empty_image_rejected():
    with pytest.raises(ValueError):
        preprocessor.preprocess_document(np.array([], dtype=np.uint8))
    with pytest.raises(Exception):
        preprocessor.load_image_from_bytes_or_path(b"not-a-valid-image", "image/png")


# ---------------------------------------------------------------------------
# 2. Multi-signal Document Classification tests
# ---------------------------------------------------------------------------

def test_marksheet_never_classified_as_passport():
    marksheet_text = (
        "SECONDARY SCHOOL LEAVING CERTIFICATE\n"
        "10TH MARKSHEET\n"
        "BOARD OF SECONDARY EDUCATION\n"
        "REGISTER NUMBER: 445566\n"
        "SURNAME: KUMAR\n"
        "NATIONALITY: INDIAN\n"
        "REPUBLIC OF INDIA\n"
        "SUBJECT CODE 101 MARKS OBTAINED 92 MAXIMUM MARKS 100\n"
        "PERCENTAGE: 88.5%"
    )
    res = document_classifier.classify(marksheet_text, {})
    assert res["classification_state"] == "NON_ID_UNSUPPORTED"
    assert res["document_type"] == "UNKNOWN / REQUIRES REVIEW"
    assert res["requires_review"] is True
    assert res["authenticity_verified"] is False


def test_generic_civic_terms_alone_return_unknown():
    generic = "REPUBLIC OF INDIA\nSURNAME: RAO\nNATIONALITY: INDIAN"
    res = document_classifier.classify(generic, {})
    assert res["classification_state"] == "UNKNOWN"
    assert res["document_type"] == "UNKNOWN / REQUIRES REVIEW"
    assert res["requires_review"] is True


def test_supported_id_classifications():
    pp = document_classifier.classify(
        "REPUBLIC OF INDIA\nPASSPORT\nTYPE P CODE IND\nP<INDKUMAR<<AARAV<<<<<<<<<<<<<<<<<<<",
        {"document_type_hint": "PASSPORT"},
    )
    assert pp["classification_state"] == "PASSPORT"
    assert pp["document_type"] == "PASSPORT"
    assert pp["authenticity_verified"] is False

    aadhaar = document_classifier.classify(
        "GOVERNMENT OF INDIA\nUNIQUE IDENTIFICATION AUTHORITY OF INDIA\nAADHAAR\nUIDAI",
        {"document_type_hint": "NATIONAL_ID_AADHAAR"},
    )
    assert aadhaar["classification_state"] == "NATIONAL_ID"
    assert aadhaar["document_type"] == "NATIONAL_ID_AADHAAR"

    pan = document_classifier.classify(
        "INCOME TAX DEPARTMENT\nPERMANENT ACCOUNT NUMBER\nGOVT. OF INDIA",
        {"document_type_hint": "TAX_IDENTITY_PAN"},
    )
    assert pan["classification_state"] == "NATIONAL_ID"
    assert pan["document_type"] == "TAX_IDENTITY_PAN"

    dl = document_classifier.classify(
        "UNION OF INDIA\nDRIVING LICENCE\nTRANSPORT DEPARTMENT\nAUTHORISATION TO DRIVE",
        {},
    )
    assert dl["classification_state"] == "DRIVING_LICENSE"
    assert dl["document_type"] == "DRIVING_LICENCE"

    voter = document_classifier.classify(
        "ELECTION COMMISSION OF INDIA\nELECTOR'S PHOTO IDENTITY CARD\nEPIC",
        {},
    )
    assert voter["classification_state"] == "OTHER_SUPPORTED_ID"
    assert voter["document_type"] == "OTHER_SUPPORTED_ID"

    blank = document_classifier.classify("", {})
    assert blank["classification_state"] == "UNKNOWN"
    assert blank["requires_review"] is True


# ---------------------------------------------------------------------------
# 3. End-to-end API integration: original integrity, preview serving & RBAC
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def phase_a_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage" / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "storage" / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "storage" / "reports"))
    db_file = tmp_path / "phase_a_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", future=True)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def _override_db():
        async with session_factory() as session:
            yield session

    prev_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_db
    try:
        async with session_factory() as db:
            owner = User(
                name="Phase A Investigator",
                email="phasea.inv@sentinel.test",
                password_hash=get_password_hash("StrongTestPass!2026"),
                role=UserRole.INVESTIGATOR.value,
                is_active=True,
                token_version=1,
            )
            outsider = User(
                name="Phase A Outsider",
                email="phasea.other@sentinel.test",
                password_hash=get_password_hash("StrongTestPass!2026"),
                role=UserRole.VERIFICATION_OFFICER.value,
                is_active=True,
                token_version=1,
            )
            db.add_all([owner, outsider])
            await db.commit()
            await db.refresh(owner)
            await db.refresh(outsider)
            yield {
                "owner_headers": {"Authorization": f"Bearer {create_access_token(owner.id, owner.role, 1)}"},
                "outsider_headers": {"Authorization": f"Bearer {create_access_token(outsider.id, outsider.role, 1)}"},
            }
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_screening_preserves_original_and_protects_preprocessed_preview(phase_a_env):
    img_bytes = _encode_png(_make_perspective_card_scene())
    expected_sha256 = hashlib.sha256(img_bytes).hexdigest()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        c_res = await client.post(
            "/api/v1/cases",
            json={"title": "Phase A Perspective Test"},
            headers=phase_a_env["owner_headers"],
        )
        assert c_res.status_code == 200
        case_id = c_res.json()["case_id"]

        u_res = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("tilted_card.png", io.BytesIO(img_bytes), "image/png")},
            headers=phase_a_env["owner_headers"],
        )
        assert u_res.status_code == 200
        doc_id = u_res.json()["document_id"]
        assert u_res.json()["sha256_hash"] == expected_sha256

        p_res = await client.post(
            f"/api/v1/screening/process/{case_id}",
            headers=phase_a_env["owner_headers"],
        )
        assert p_res.status_code == 200
        case_payload = p_res.json()
        doc_payload = case_payload["documents"][0]

        # Original SHA-256 unchanged after preprocessing & screening.
        assert doc_payload["sha256_hash"] == expected_sha256
        artifacts = doc_payload["forensic_result"]["compression_artifacts"]
        preproc = artifacts["preprocessing"]
        cls_info = artifacts["classification"]

        # Internal server path must never leak in API response.
        assert "preprocessed_image_path" not in preproc
        assert preproc["preprocessed_preview_available"] is True
        assert preproc["perspective_correction_applied"] is True
        assert preproc["original_bytes_modified"] is False
        assert cls_info["classification_state"] in (
            "PASSPORT",
            "NATIONAL_ID",
            "DRIVING_LICENSE",
            "OTHER_SUPPORTED_ID",
            "NON_ID_UNSUPPORTED",
            "UNKNOWN",
        )

        # Authorized owner can fetch both original (unchanged bytes) and preprocessed preview PNG.
        orig_res = await client.get(
            f"/api/v1/documents/{doc_id}/file",
            headers=phase_a_env["owner_headers"],
        )
        assert orig_res.status_code == 200
        assert hashlib.sha256(orig_res.content).hexdigest() == expected_sha256

        proc_res = await client.get(
            f"/api/v1/documents/{doc_id}/file?derived=true&artifact=preprocessed",
            headers=phase_a_env["owner_headers"],
        )
        assert proc_res.status_code == 200
        assert proc_res.headers["content-type"].startswith("image/png")
        assert proc_res.content.startswith(b"\x89PNG\r\n\x1a\n")

        # Unauthorized user is blocked from preprocessed preview.
        denied_res = await client.get(
            f"/api/v1/documents/{doc_id}/file?derived=true&artifact=preprocessed",
            headers=phase_a_env["outsider_headers"],
        )
        assert denied_res.status_code == 403

        # Unsupported artifact query parameter fails closed with 400.
        bad_art = await client.get(
            f"/api/v1/documents/{doc_id}/file?derived=true&artifact=unknown",
            headers=phase_a_env["owner_headers"],
        )
        assert bad_art.status_code == 400
