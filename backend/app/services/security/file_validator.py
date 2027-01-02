import hashlib
import io
import os
import re
from typing import Tuple, Optional
from fastapi import HTTPException, UploadFile, status
from PIL import Image
from pypdf import PdfReader
from app.core.config import settings

# Prevent decompression bombs globally in PIL
Image.MAX_IMAGE_PIXELS = settings.MAX_IMAGE_PIXELS

EXT_MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}

_PDF_DANGEROUS_TOKENS = (
    b"/JavaScript",
    b"/JS",
    b"/OpenAction",
    b"/Launch",
    b"/RichMedia",
    b"/EmbeddedFiles",
)


class FileValidationError(HTTPException):
    def __init__(self, detail: str):
        super().__init__(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def calculate_sha256(data: bytes) -> str:
    """Computes real cryptographic SHA-256 hash of byte buffer."""
    hasher = hashlib.sha256()
    hasher.update(data)
    return hasher.hexdigest()


def sanitize_filename(filename: Optional[str]) -> str:
    if not filename:
        raise FileValidationError("Missing filename in upload.")
    base = os.path.basename(filename.strip())
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    cleaned = cleaned.lstrip(".")
    if not cleaned:
        cleaned = "uploaded_evidence"
    return cleaned[:180]


async def read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Streams uploaded file in 64KB chunks and aborts before excessive memory use."""
    chunks = []
    total = 0
    chunk_size = 64 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise FileValidationError(
                f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB}MB."
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _detect_magic_mime(content: bytes) -> Optional[str]:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"RIFF") and len(content) >= 12 and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def _validate_image_container(content: bytes) -> None:
    try:
        with Image.open(io.BytesIO(content)) as img:
            w, h = img.size
            if w <= 0 or h <= 0:
                raise FileValidationError("Image has invalid zero dimensions.")
            if w > settings.MAX_IMAGE_DIMENSION or h > settings.MAX_IMAGE_DIMENSION:
                raise FileValidationError(
                    f"Image dimensions ({w}x{h}) exceed maximum allowed {settings.MAX_IMAGE_DIMENSION}px."
                )
            if w * h > settings.MAX_IMAGE_PIXELS:
                raise FileValidationError("Image pixel count exceeds safety cap.")
            img.verify()
    except FileValidationError:
        raise
    except Image.DecompressionBombError:
        raise FileValidationError("Image rejected by decompression bomb safeguard.")
    except Exception:
        raise FileValidationError("Corrupted or invalid image container.")


def _validate_pdf_container(content: bytes) -> None:
    for token in _PDF_DANGEROUS_TOKENS:
        matched = (
            bool(re.search(rb"/JS(?![A-Za-z0-9])", content))
            if token == b"/JS"
            else (token in content)
        )
        if matched:
            raise FileValidationError(
                f"PDF rejected: contains potentially hazardous active object ({token.decode('ascii', errors='ignore')})."
            )
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise FileValidationError("PDF rejected: password-protected or encrypted PDFs are not permitted.")
        if len(reader.pages) == 0:
            raise FileValidationError("PDF contains zero pages.")
        root = reader.trailer.get("/Root", {})
        if hasattr(root, "get_object"):
            root = root.get_object()
        if isinstance(root, dict):
            if "/OpenAction" in root or "/AA" in root:
                raise FileValidationError("PDF rejected: automatic action triggers are not permitted.")
            if "/XFA" in str(root.get("/AcroForm", "")):
                raise FileValidationError("PDF rejected: dynamic XFA forms are not permitted.")
        for page in reader.pages[:20]:
            if "/AA" in page:
                raise FileValidationError("PDF rejected: page-level automatic action triggers are not permitted.")
    except FileValidationError:
        raise
    except Exception:
        raise FileValidationError("Corrupted or malformed PDF structure.")


async def validate_uploaded_file(file: UploadFile) -> Tuple[bytes, str, str, int, str]:
    """
    Validates uploaded file against extension/MIME parity, bounded size, binary magic bytes,
    image pixel caps, and PDF active-content checks.
    Returns: (content_bytes, detected_mime, sha256_hash, file_size, safe_original_filename)
    """
    safe_name = sanitize_filename(file.filename)
    _, ext = os.path.splitext(safe_name.lower())
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise FileValidationError(f"Unsupported file extension: {ext}. Allowed: {settings.ALLOWED_EXTENSIONS}")

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    content = await read_upload_bounded(file, max_bytes)
    file_size = len(content)

    if file_size < 16:
        raise FileValidationError("File is empty or corrupted (size under 16 bytes).")

    detected_mime = _detect_magic_mime(content)
    if not detected_mime:
        raise FileValidationError("File failed binary signature validation. Not a genuine JPEG, PNG, WEBP, or PDF.")

    expected_mime = EXT_MIME_MAP.get(ext)
    if expected_mime != detected_mime:
        raise FileValidationError(
            f"Extension ({ext}) does not match actual binary content type ({detected_mime})."
        )

    if detected_mime == "application/pdf":
        _validate_pdf_container(content)
    else:
        _validate_image_container(content)

    sha256_hash = calculate_sha256(content)
    return content, detected_mime, sha256_hash, file_size, safe_name


async def validate_ef_sod_upload(file: UploadFile) -> Tuple[bytes, str, str, int, str]:
    """Strictly validates an optional ICAO Doc 9303 binary EF.SOD chip artifact."""
    safe_name = sanitize_filename(file.filename)
    _, ext = os.path.splitext(safe_name.lower())
    allowed_sod_exts = {".sod", ".der", ".bin"}
    if ext not in allowed_sod_exts:
        raise FileValidationError(
            f"Unsupported EF.SOD file extension: {ext}. Allowed: {sorted(allowed_sod_exts)}"
        )

    max_sod_bytes = 256 * 1024  # Matches MAX_EF_SOD_BYTES in icao_passive_auth.py
    content = await read_upload_bounded(file, max_sod_bytes)
    file_size = len(content)
    if file_size < 16:
        raise FileValidationError("EF.SOD payload is too small to be a valid DER CMS structure.")
    if content[0] != 0x30:
        raise FileValidationError("EF.SOD rejected: expected ASN.1 DER SEQUENCE header (0x30).")

    sha256_hash = calculate_sha256(content)
    return content, "application/octet-stream", sha256_hash, file_size, safe_name
