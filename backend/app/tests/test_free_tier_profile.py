"""Regression tests for the SENTINEL Free-Tier Demo Profile.

Covers:
1. Lazy EasyOCR importing (zero easyocr/torch import when USE_EASYOCR=false).
2. Lazy EasyOCR activation when USE_EASYOCR=true and Tesseract fallback when disabled.
3. Neon PostgreSQL direct & pooled URL normalization for asyncpg (without logging secrets).
4. Free-tier image dimension (2000 px), pixel (4 MP), and upload size enforcement.
"""
import io
import os
import subprocess
import sys
import types
from unittest.mock import MagicMock

import numpy as np
from PIL import Image
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.datastructures import UploadFile

os.environ["ENVIRONMENT"] = "test"
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings  # noqa: E402
from app.database.session import normalize_database_url_and_connect_args  # noqa: E402
from app.services.ai.ocr_service import OCRService  # noqa: E402
from app.services.security.file_validator import (  # noqa: E402
    FileValidationError,
    _validate_image_container,
    validate_uploaded_file,
)


def _png_bytes(width: int, height: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (240, 240, 240)).save(buf, format="PNG")
    return buf.getvalue()


def test_app_main_does_not_import_easyocr_or_torch_when_disabled():
    env = dict(os.environ)
    env["ENVIRONMENT"] = "test"
    env["USE_EASYOCR"] = "false"
    code = (
        f"import sys; sys.path.insert(0, {BACKEND_DIR!r}); "
        "import app.services.ai.ocr_service; "
        "import app.main; "
        "assert 'easyocr' not in sys.modules, 'easyocr imported unexpectedly'; "
        "assert 'torch' not in sys.modules, 'torch imported unexpectedly'; "
        "print('LAZY_IMPORT_OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, f"Subprocess failed: {proc.stderr}"
    assert "LAZY_IMPORT_OK" in proc.stdout


def test_easyocr_disabled_uses_tesseract_and_does_not_fabricate(monkeypatch):
    monkeypatch.setattr(settings, "USE_EASYOCR", False)
    svc = OCRService()

    # Even if easyocr were present, _get_easyocr_reader must return None when disabled.
    fake_easyocr = types.SimpleNamespace(Reader=MagicMock(side_effect=AssertionError("Must not be called")))
    monkeypatch.setitem(sys.modules, "easyocr", fake_easyocr)
    assert svc._get_easyocr_reader() is None
    assert svc.get_runtime_status()["easyocr_enabled"] is False

    monkeypatch.setattr("app.services.ai.ocr_service._HAS_PYTESSERACT", True)
    monkeypatch.setattr(OCRService, "_run_tesseract", staticmethod(lambda _img, confs: (confs.append(88.0) or "DOC TEXT")))
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    out = svc.extract_text(img, preferred_engine="AUTO_SELECT")
    assert out["engine_used"] == "TESSERACT_OCR"
    assert out["extracted_text"] == "DOC TEXT"
    assert fake_easyocr.Reader.call_count == 0

    # When Tesseract produces no text and EasyOCR is disabled, return empty text (never fabricate).
    monkeypatch.setattr(OCRService, "_run_tesseract", staticmethod(lambda _img, _confs: None))
    empty_out = svc.extract_text(img, preferred_engine="AUTO_SELECT")
    assert empty_out["extracted_text"] == ""
    assert empty_out["engine_used"] == "NONE"


def test_easyocr_lazily_imported_only_when_explicitly_enabled(monkeypatch):
    monkeypatch.setattr(settings, "USE_EASYOCR", True)
    monkeypatch.setattr(settings, "EASYOCR_DOWNLOAD_ENABLED", False)
    monkeypatch.setattr("app.services.ai.ocr_service._HAS_EASYOCR", True)

    sentinel_reader = object()
    fake_reader_cls = MagicMock(return_value=sentinel_reader)
    fake_easyocr = types.SimpleNamespace(Reader=fake_reader_cls)
    monkeypatch.setitem(sys.modules, "easyocr", fake_easyocr)

    svc = OCRService()
    assert svc._get_easyocr_reader() is sentinel_reader
    fake_reader_cls.assert_called_once()


def test_neon_direct_url_normalization():
    raw = "postgres://demo_user:demo_secret_token@ep-cool-forest-12345.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    clean_url, connect_args = normalize_database_url_and_connect_args(raw)
    assert clean_url == "postgresql+asyncpg://demo_user:demo_secret_token@ep-cool-forest-12345.us-east-2.aws.neon.tech/neondb"
    assert "sslmode" not in clean_url
    assert "channel_binding" not in clean_url
    assert connect_args == {"ssl": "require"}

    raw_pg = "postgresql://demo_user:demo_secret_token@ep-direct.eu-central-1.aws.neon.tech/neondb?sslmode=verify-full&channel_binding=require"
    clean_pg, args_pg = normalize_database_url_and_connect_args(raw_pg)
    assert clean_pg.startswith("postgresql+asyncpg://")
    assert args_pg == {"ssl": "verify-full"}  # never downgraded

    raw_dis = "postgresql+asyncpg://demo_user:demo_secret_token@127.0.0.1:5432/sentinel?sslmode=disable"
    _, args_dis = normalize_database_url_and_connect_args(raw_dis)
    assert args_dis == {"ssl": False}

    # SQLAlchemy asyncpg engine accepts normalized URL + connect_args cleanly without opening network connection.
    eng = create_async_engine(clean_url, connect_args=connect_args)
    assert eng.dialect.name == "postgresql"


def test_neon_pooled_url_disables_statement_cache():
    raw = "postgresql://demo_user:demo_secret_token@ep-cool-forest-12345-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require&application_name=sentinel"
    clean_url, connect_args = normalize_database_url_and_connect_args(raw)
    assert clean_url == "postgresql+asyncpg://demo_user:demo_secret_token@ep-cool-forest-12345-pooler.us-east-2.aws.neon.tech/neondb?application_name=sentinel"
    assert connect_args == {"ssl": "require", "statement_cache_size": 0}

    eng = create_async_engine(clean_url, connect_args=connect_args)
    assert eng.dialect.name == "postgresql"


def test_sqlite_url_unchanged():
    raw = "sqlite+aiosqlite:///C:/tmp/test.db"
    clean_url, connect_args = normalize_database_url_and_connect_args(raw)
    assert clean_url == raw
    assert connect_args == {"check_same_thread": False, "timeout": 5.0}


@pytest.mark.asyncio
async def test_free_tier_image_dimension_pixel_and_size_limits(monkeypatch):
    monkeypatch.setattr(settings, "MAX_IMAGE_DIMENSION", 2000)
    monkeypatch.setattr(settings, "MAX_IMAGE_PIXELS", 4_000_000)
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)

    # Supported 2000x2000 (4.0 MP exact) passes container validation.
    _validate_image_container(_png_bytes(2000, 2000))

    # Over 2000 px width rejected safely.
    with pytest.raises(FileValidationError, match="exceed maximum allowed 2000px"):
        _validate_image_container(_png_bytes(2001, 100))

    # Under 2000 px cap? Test pixel-count cap explicitly with lower pixel limit.
    monkeypatch.setattr(settings, "MAX_IMAGE_PIXELS", 500_000)
    with pytest.raises(FileValidationError, match="pixel count exceeds safety cap"):
        _validate_image_container(_png_bytes(800, 800))

    # Oversized upload byte stream rejected safely before processing.
    oversized = b"\x89PNG\r\n\x1a\n" + b"0" * (1024 * 1024 + 32)
    upload = UploadFile(file=io.BytesIO(oversized), filename="big.png")
    with pytest.raises(FileValidationError, match="exceeds maximum allowed size"):
        await validate_uploaded_file(upload)
