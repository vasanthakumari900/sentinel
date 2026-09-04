import os
import uuid
from typing import Tuple
from app.core.config import settings


class StorageService:
    @staticmethod
    def save_evidence(case_id: str, filename: str, content: bytes) -> Tuple[str, str]:
        """
        Saves original immutable evidence file to disk under randomized safe filename.
        Returns: (relative_or_abs_path, safe_filename)
        """
        os.makedirs(settings.STORAGE_DIR, exist_ok=True)
        _, ext = os.path.splitext(filename.lower())
        safe_filename = f"evd_{case_id}_{uuid.uuid4().hex[:12]}{ext}"
        storage_path = os.path.join(settings.STORAGE_DIR, safe_filename)
        
        with open(storage_path, "wb") as f:
            f.write(content)
            
        return storage_path, safe_filename

    @staticmethod
    def get_evidence_path(filename: str) -> str:
        return os.path.join(settings.STORAGE_DIR, filename)

    @staticmethod
    def save_derived_image(case_id: str, prefix: str, image_bytes: bytes, ext: str = ".png") -> str:
        """Saves derived forensic overlays or crops into derived directory."""
        os.makedirs(settings.DERIVED_DIR, exist_ok=True)
        derived_filename = f"{prefix}_{case_id}_{uuid.uuid4().hex[:8]}{ext}"
        derived_path = os.path.join(settings.DERIVED_DIR, derived_filename)
        
        with open(derived_path, "wb") as f:
            f.write(image_bytes)
            
        return derived_path


storage_service = StorageService()
