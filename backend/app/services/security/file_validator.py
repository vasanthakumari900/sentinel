import hashlib
import os
from typing import Tuple, Optional
from fastapi import UploadFile, HTTPException, status
from app.core.config import settings

# Magic byte signatures
MAGIC_NUMBERS = {
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/webp": [b"RIFF"],  # With 'WEBP' at offset 8
    "application/pdf": [b"%PDF-"]
}


class FileValidationError(HTTPException):
    def __init__(self, detail: str):
        super().__init__(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def calculate_sha256(data: bytes) -> str:
    """Computes real cryptographic SHA-256 hash of byte buffer."""
    hasher = hashlib.sha256()
    hasher.update(data)
    return hasher.hexdigest()


async def validate_uploaded_file(file: UploadFile) -> Tuple[bytes, str, str, int]:
    """
    Validates uploaded file against MIME type, size limit, and real binary magic signatures.
    Returns: (content_bytes, detected_mime, sha256_hash, file_size)
    """
    if not file.filename:
        raise FileValidationError("Missing filename in upload.")

    _, ext = os.path.splitext(file.filename.lower())
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise FileValidationError(f"Unsupported file extension: {ext}. Allowed: {settings.ALLOWED_EXTENSIONS}")

    content = await file.read()
    file_size = len(content)

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if file_size > max_bytes:
        raise FileValidationError(f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB}MB.")

    if file_size < 16:
        raise FileValidationError("File is empty or corrupted (size under 16 bytes).")

    # Magic byte header verification
    detected_mime: Optional[str] = None

    if content.startswith(b"\xff\xd8\xff"):
        detected_mime = "image/jpeg"
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        detected_mime = "image/png"
    elif content.startswith(b"%PDF-"):
        detected_mime = "application/pdf"
    elif content.startswith(b"RIFF") and len(content) >= 12 and content[8:12] == b"WEBP":
        detected_mime = "image/webp"

    if not detected_mime:
        raise FileValidationError("File failed binary signature validation. Not a genuine JPEG, PNG, WEBP, or PDF.")

    sha256_hash = calculate_sha256(content)
    return content, detected_mime, sha256_hash, file_size
