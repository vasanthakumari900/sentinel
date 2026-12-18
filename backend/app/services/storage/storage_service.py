import os
import tempfile
import uuid
from typing import Any, Dict, Optional, Tuple
from app.core.config import settings
from app.core.crypto import crypto_service
from app.services.security.pii_redactor import sanitize_exception_message


class StorageService:
    @staticmethod
    def _ensure_safe_path(filepath: str) -> str:
        # Resolve symlinks so symlink targets cannot escape designated storage roots.
        abs_target = os.path.realpath(os.path.abspath(filepath))
        allowed_roots = [
            os.path.realpath(os.path.abspath(settings.STORAGE_DIR)),
            os.path.realpath(os.path.abspath(settings.DERIVED_DIR)),
            os.path.realpath(os.path.abspath(settings.REPORTS_DIR)),
        ]
        if not any(abs_target == root or abs_target.startswith(root + os.sep) for root in allowed_roots):
            raise ValueError("Access outside designated storage directories is forbidden.")
        return abs_target

    @classmethod
    def write_encrypted_atomic(cls, filepath: str, encrypted_bytes: bytes) -> str:
        """Atomically writes encrypted bytes inside a managed storage directory."""
        safe_path = cls._ensure_safe_path(filepath)
        parent = os.path.dirname(safe_path)
        os.makedirs(parent, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".tmp_enc_", dir=parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(encrypted_bytes)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, safe_path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise
        return safe_path

    @classmethod
    def save_evidence(cls, case_id: str, filename: str, content: bytes) -> Tuple[str, str]:
        """Encrypts and saves immutable evidence file to disk under randomized filename."""
        os.makedirs(settings.STORAGE_DIR, exist_ok=True)
        _, ext = os.path.splitext(filename.lower())
        safe_filename = f"evd_{case_id}_{uuid.uuid4().hex[:12]}{ext}"
        storage_path = os.path.join(settings.STORAGE_DIR, safe_filename)

        encrypted = crypto_service.encrypt_bytes(content)
        cls.write_encrypted_atomic(storage_path, encrypted)
        return storage_path, safe_filename

    @staticmethod
    def get_evidence_path(filename: str) -> str:
        safe_base = os.path.basename(filename)
        return os.path.join(settings.STORAGE_DIR, safe_base)

    @classmethod
    def save_derived_image(cls, case_id: str, prefix: str, image_bytes: bytes, ext: str = ".png") -> str:
        """Encrypts and saves derived forensic overlays into derived directory."""
        os.makedirs(settings.DERIVED_DIR, exist_ok=True)
        derived_filename = f"{prefix}_{case_id}_{uuid.uuid4().hex[:8]}{ext}"
        derived_path = os.path.join(settings.DERIVED_DIR, derived_filename)

        encrypted = crypto_service.encrypt_bytes(image_bytes)
        cls.write_encrypted_atomic(derived_path, encrypted)
        return derived_path

    @classmethod
    def save_report_bytes(cls, filename: str, pdf_bytes: bytes) -> str:
        """Encrypts and saves generated PDF dossiers on disk."""
        os.makedirs(settings.REPORTS_DIR, exist_ok=True)
        safe_name = os.path.basename(filename)
        report_path = os.path.join(settings.REPORTS_DIR, safe_name)

        encrypted = crypto_service.encrypt_bytes(pdf_bytes)
        cls.write_encrypted_atomic(report_path, encrypted)
        return report_path

    @classmethod
    def read_raw_bytes(cls, filepath: str) -> bytes:
        safe_path = cls._ensure_safe_path(filepath)
        with open(safe_path, "rb") as f:
            return f.read()

    @classmethod
    def read_decrypted_bytes(cls, filepath: str) -> bytes:
        raw = cls.read_raw_bytes(filepath)
        return crypto_service.decrypt_bytes(raw)

    @classmethod
    def secure_delete_file(cls, filepath: Optional[str], passes: Optional[int] = None) -> bool:
        """
        Best-effort file overwrite before unlinking inside managed directories.

        Note: File-level overwrites cannot guarantee physical erasure on SSDs
        (wear-leveling), copy-on-write filesystems, or cloud storage/snapshots.
        Production erasure relies on cryptographic erasure (DEK rotation + key destruction).
        """
        if not filepath:
            return False
        safe_path = cls._ensure_safe_path(filepath)
        if not os.path.exists(safe_path) or not os.path.isfile(safe_path):
            return False

        num_passes = max(1, int(passes if passes is not None else settings.SECURE_DELETE_PASSES))
        file_size = os.path.getsize(safe_path)
        if file_size > 0:
            chunk_size = 65536
            with open(safe_path, "r+b") as f:
                for p in range(num_passes):
                    f.seek(0)
                    remaining = file_size
                    is_final_zero = p == num_passes - 1 and num_passes > 1
                    while remaining > 0:
                        to_write = min(chunk_size, remaining)
                        buf = (b"\x00" * to_write) if is_final_zero else os.urandom(to_write)
                        f.write(buf)
                        remaining -= to_write
                    f.flush()
                    os.fsync(f.fileno())
        os.remove(safe_path)
        return True

    @classmethod
    def delete_managed_file(cls, filepath: Optional[str]) -> bool:
        if not filepath:
            return False
        try:
            return cls.secure_delete_file(filepath)
        except Exception:
            return False

    @classmethod
    def verify_and_secure_delete(cls, filepath: Optional[str], passes: Optional[int] = None) -> Dict[str, Any]:
        """
        Perform best-effort overwrite/unlink inside managed storage and explicitly verify absence.

        Distinguishes empty paths, already-missing files, verified unlinks, and I/O or boundary
        failures without swallowing exceptions. Note: OS-level file overwrite/unlink does NOT
        guarantee physical sector erasure on SSDs, COW filesystems, or backups; cryptographic
        erasure relies on key rotation/destruction.
        """
        if not filepath or not str(filepath).strip():
            return {
                "status": "SKIPPED_EMPTY",
                "verified_absent": True,
                "deleted": False,
                "error": None,
            }

        try:
            safe_path = cls._ensure_safe_path(filepath)
        except Exception as exc:
            return {
                "status": "FAILED",
                "verified_absent": False,
                "deleted": False,
                "error": sanitize_exception_message(exc),
            }

        if not os.path.exists(safe_path):
            return {
                "status": "ALREADY_MISSING",
                "verified_absent": True,
                "deleted": False,
                "error": None,
            }

        if not os.path.isfile(safe_path):
            return {
                "status": "FAILED",
                "verified_absent": False,
                "deleted": False,
                "error": "Target path is not a regular file.",
            }

        try:
            cls.secure_delete_file(safe_path, passes=passes)
        except Exception as exc:
            return {
                "status": "FAILED",
                "verified_absent": False,
                "deleted": False,
                "error": sanitize_exception_message(exc),
            }

        if os.path.exists(safe_path):
            return {
                "status": "FAILED",
                "verified_absent": False,
                "deleted": False,
                "error": "Target file still exists on disk after unlink verification.",
            }

        return {
            "status": "DELETED_VERIFIED",
            "verified_absent": True,
            "deleted": True,
            "error": None,
        }


storage_service = StorageService()
