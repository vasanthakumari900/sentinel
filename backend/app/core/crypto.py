import base64
import hashlib
import hmac
import json
import os
import re
import struct
from typing import Any, Dict, List, Optional, Tuple
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator
from app.core.config import settings

FILE_MAGIC_HEADER_V1 = b"SENTINEL_ENC_V1:"
FILE_MAGIC_HEADER = FILE_MAGIC_HEADER_V1
FILE_MAGIC_HEADER_V2 = b"SENTINEL_ENC_V2:"
TEXT_PREFIX_V1 = "enc:v1:"
TEXT_PREFIX = TEXT_PREFIX_V1
TEXT_PREFIX_V2 = "enc:v2:"
_NONCE_LEN = 12
_KEY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def _derive_subkey(info: bytes, master_secret: Optional[str] = None) -> bytes:
    """Derives an isolated 256-bit V1 subkey via HKDF-SHA256."""
    master = (master_secret if master_secret is not None else settings.resolved_encryption_key).encode("utf-8")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"sentinel-id-hkdf-salt-v1",
        info=info,
    )
    return hkdf.derive(master)


def _derive_v2_aes_key(key_id: str, master_secret: str) -> bytes:
    """Derives an isolated 256-bit key-ID-bound subkey via HKDF-SHA256."""
    if not _KEY_ID_RE.match(key_id):
        raise ValueError(f"Invalid encryption key identifier '{key_id}'.")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"sentinel-id-hkdf-salt-v2",
        info=f"sentinel-aes256-gcm-v2:{key_id}".encode("utf-8"),
    )
    return hkdf.derive(master_secret.encode("utf-8"))


class CryptoService:
    """Provides versioned AES-256-GCM authenticated encryption and HMAC-SHA256 integrity helpers."""

    @classmethod
    def active_key_id(cls) -> str:
        kid = (settings.ENCRYPTION_ACTIVE_KEY_ID or "k1").strip()
        if not _KEY_ID_RE.match(kid):
            raise ValueError(f"Invalid ENCRYPTION_ACTIVE_KEY_ID '{kid}'.")
        return kid

    @classmethod
    def configured_key_ids(cls) -> List[str]:
        return list(settings.resolved_encryption_keyring().keys())

    @classmethod
    def _candidate_secrets_for_legacy(cls, keyring: Dict[str, str]) -> List[str]:
        ordered: List[str] = []
        active_id = cls.active_key_id()
        for preferred in ("v1", "k1", active_id):
            secret = keyring.get(preferred)
            if secret and secret not in ordered:
                ordered.append(secret)
        if settings.DATA_ENCRYPTION_KEY and settings.DATA_ENCRYPTION_KEY not in ordered:
            ordered.append(settings.DATA_ENCRYPTION_KEY)
        for secret in keyring.values():
            if secret not in ordered:
                ordered.append(secret)
        return ordered

    @classmethod
    def _audit_hmac_secrets(cls) -> List[str]:
        return settings.resolved_audit_hmac_keys()

    @classmethod
    def _audit_hmac_key(cls) -> bytes:
        secrets_list = cls._audit_hmac_secrets()
        return _derive_subkey(b"sentinel-hmac-sha256-audit-chain", secrets_list[0])

    @classmethod
    def encrypt_bytes(cls, plaintext: bytes, aad: Optional[bytes] = None, key_id: Optional[str] = None) -> bytes:
        keyring = settings.resolved_encryption_keyring()
        target_kid = (key_id or cls.active_key_id()).strip()
        if target_kid not in keyring:
            raise ValueError(f"Encryption key identifier '{target_kid}' is not present in keyring.")
        if not _KEY_ID_RE.match(target_kid):
            raise ValueError(f"Invalid key identifier '{target_kid}'.")

        meta_bytes = json.dumps(
            {"alg": "AES-256-GCM", "kdf": "HKDF-SHA256", "kid": target_kid, "v": 2},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        header = FILE_MAGIC_HEADER_V2 + struct.pack(">H", len(meta_bytes)) + meta_bytes
        effective_aad = header + (aad or b"")

        nonce = os.urandom(_NONCE_LEN)
        aesgcm = AESGCM(_derive_v2_aes_key(target_kid, keyring[target_kid]))
        ciphertext = aesgcm.encrypt(nonce, plaintext, effective_aad)
        return header + nonce + ciphertext

    @classmethod
    def inspect_bytes_metadata(cls, data: bytes) -> Dict[str, Any]:
        if data.startswith(FILE_MAGIC_HEADER_V2):
            rest = data[len(FILE_MAGIC_HEADER_V2):]
            if len(rest) < 2:
                raise ValueError("Corrupted V2 encrypted payload header.")
            meta_len = struct.unpack(">H", rest[:2])[0]
            if meta_len == 0 or len(rest) < 2 + meta_len + _NONCE_LEN + 1:
                raise ValueError("Truncated V2 encrypted payload metadata.")
            meta = json.loads(rest[2:2 + meta_len].decode("utf-8"))
            if not isinstance(meta, dict) or meta.get("v") != 2 or not meta.get("kid") or not _KEY_ID_RE.match(str(meta["kid"])):
                raise ValueError("Invalid V2 encrypted payload metadata.")
            return {
                "v": 2,
                "kid": str(meta["kid"]),
                "alg": str(meta.get("alg", "AES-256-GCM")),
                "kdf": str(meta.get("kdf", "HKDF-SHA256")),
            }
        if data.startswith(FILE_MAGIC_HEADER_V1):
            return {"v": 1, "kid": "legacy-v1", "alg": "AES-256-GCM", "kdf": "HKDF-SHA256"}
        return {"v": 0, "kid": None, "alg": "PLAINTEXT", "kdf": None}

    @classmethod
    def decrypt_bytes(cls, data: bytes, aad: Optional[bytes] = None) -> bytes:
        keyring = settings.resolved_encryption_keyring()

        if data.startswith(FILE_MAGIC_HEADER_V2):
            rest = data[len(FILE_MAGIC_HEADER_V2):]
            if len(rest) < 2:
                raise ValueError("Corrupted V2 encrypted payload.")
            meta_len = struct.unpack(">H", rest[:2])[0]
            header_end = 2 + meta_len
            if meta_len == 0 or len(rest) <= header_end + _NONCE_LEN:
                raise ValueError("Corrupted V2 encrypted payload.")

            meta = json.loads(rest[2:header_end].decode("utf-8"))
            if not isinstance(meta, dict) or meta.get("v") != 2:
                raise ValueError("Invalid V2 ciphertext version metadata.")
            kid = str(meta.get("kid") or "")
            if not _KEY_ID_RE.match(kid):
                raise ValueError("Invalid V2 key identifier in ciphertext metadata.")
            if kid not in keyring:
                raise ValueError(f"Decryption key identifier '{kid}' is not available in keyring.")

            header = FILE_MAGIC_HEADER_V2 + rest[:header_end]
            effective_aad = header + (aad or b"")
            nonce = rest[header_end:header_end + _NONCE_LEN]
            ciphertext = rest[header_end + _NONCE_LEN:]
            aesgcm = AESGCM(_derive_v2_aes_key(kid, keyring[kid]))
            return aesgcm.decrypt(nonce, ciphertext, effective_aad)

        if data.startswith(FILE_MAGIC_HEADER_V1):
            payload = data[len(FILE_MAGIC_HEADER_V1):]
            if len(payload) <= _NONCE_LEN:
                raise ValueError("Corrupted encrypted payload.")
            nonce = payload[:_NONCE_LEN]
            ciphertext = payload[_NONCE_LEN:]
            for candidate_secret in cls._candidate_secrets_for_legacy(keyring):
                try:
                    aesgcm = AESGCM(_derive_subkey(b"sentinel-aes256-gcm-data-at-rest", candidate_secret))
                    return aesgcm.decrypt(nonce, ciphertext, aad)
                except InvalidTag:
                    continue
            raise ValueError("Unable to authenticate V1 encrypted file payload with configured keys.")

        # Legacy unencrypted file fallback
        return data

    @classmethod
    def encrypt_text(cls, plaintext: str, key_id: Optional[str] = None) -> str:
        keyring = settings.resolved_encryption_keyring()
        target_kid = (key_id or cls.active_key_id()).strip()
        if target_kid not in keyring:
            raise ValueError(f"Encryption key identifier '{target_kid}' is not present in keyring.")
        if not _KEY_ID_RE.match(target_kid):
            raise ValueError(f"Invalid key identifier '{target_kid}'.")

        nonce = os.urandom(_NONCE_LEN)
        aad = f"{TEXT_PREFIX_V2}{target_kid}".encode("ascii")
        aesgcm = AESGCM(_derive_v2_aes_key(target_kid, keyring[target_kid]))
        ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), aad)
        encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return f"{TEXT_PREFIX_V2}{target_kid}:{encoded}"

    @classmethod
    def inspect_text_metadata(cls, value: str) -> Dict[str, Any]:
        if value.startswith(TEXT_PREFIX_V2):
            rest = value[len(TEXT_PREFIX_V2):]
            kid, sep, payload = rest.partition(":")
            if not sep or not _KEY_ID_RE.match(kid) or not payload:
                raise ValueError("Malformed V2 encrypted text payload.")
            return {"v": 2, "kid": kid, "alg": "AES-256-GCM", "kdf": "HKDF-SHA256"}
        if value.startswith(TEXT_PREFIX_V1):
            return {"v": 1, "kid": "legacy-v1", "alg": "AES-256-GCM", "kdf": "HKDF-SHA256"}
        return {"v": 0, "kid": None, "alg": "PLAINTEXT", "kdf": None}

    @classmethod
    def decrypt_text(cls, value: str) -> str:
        keyring = settings.resolved_encryption_keyring()

        if value.startswith(TEXT_PREFIX_V2):
            rest = value[len(TEXT_PREFIX_V2):]
            kid, sep, b64_payload = rest.partition(":")
            if not sep or not _KEY_ID_RE.match(kid) or not b64_payload:
                raise ValueError("Corrupted V2 encrypted text value.")
            if kid not in keyring:
                raise ValueError(f"Decryption key identifier '{kid}' is not available in keyring.")
            raw = base64.urlsafe_b64decode(b64_payload.encode("ascii"))
            if len(raw) <= _NONCE_LEN:
                raise ValueError("Corrupted V2 encrypted text payload.")
            nonce = raw[:_NONCE_LEN]
            ciphertext = raw[_NONCE_LEN:]
            aad = f"{TEXT_PREFIX_V2}{kid}".encode("ascii")
            aesgcm = AESGCM(_derive_v2_aes_key(kid, keyring[kid]))
            return aesgcm.decrypt(nonce, ciphertext, aad).decode("utf-8")

        if value.startswith(TEXT_PREFIX_V1):
            raw = base64.urlsafe_b64decode(value[len(TEXT_PREFIX_V1):].encode("ascii"))
            if len(raw) <= _NONCE_LEN:
                raise ValueError("Corrupted encrypted text payload.")
            nonce = raw[:_NONCE_LEN]
            ciphertext = raw[_NONCE_LEN:]
            for candidate_secret in cls._candidate_secrets_for_legacy(keyring):
                try:
                    aesgcm = AESGCM(_derive_subkey(b"sentinel-aes256-gcm-data-at-rest", candidate_secret))
                    return aesgcm.decrypt(nonce, ciphertext, None).decode("utf-8")
                except InvalidTag:
                    continue
            raise ValueError("Unable to authenticate V1 encrypted text with configured keys.")

        return value

    @classmethod
    def reencrypt_bytes(
        cls,
        data: bytes,
        aad: Optional[bytes] = None,
        target_key_id: Optional[str] = None,
    ) -> Tuple[bytes, bool]:
        target = (target_key_id or cls.active_key_id()).strip()
        meta = cls.inspect_bytes_metadata(data)
        if meta["v"] == 2 and meta["kid"] == target:
            return data, False
        plaintext = cls.decrypt_bytes(data, aad=aad)
        return cls.encrypt_bytes(plaintext, aad=aad, key_id=target), True

    @classmethod
    def reencrypt_text(
        cls,
        value: str,
        target_key_id: Optional[str] = None,
    ) -> Tuple[str, bool]:
        target = (target_key_id or cls.active_key_id()).strip()
        meta = cls.inspect_text_metadata(value)
        if meta["v"] == 2 and meta["kid"] == target:
            return value, False
        plaintext = cls.decrypt_text(value)
        return cls.encrypt_text(plaintext, key_id=target), True

    @classmethod
    def compute_chain_hmac(cls, payload: str) -> str:
        """Computes keyed HMAC-SHA256 over canonical log/ledger chain payload."""
        return hmac.new(cls._audit_hmac_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()

    @classmethod
    def verify_chain_hmac(cls, payload: str, expected_hex: str) -> bool:
        expected = expected_hex or ""
        for secret in cls._audit_hmac_secrets():
            key = _derive_subkey(b"sentinel-hmac-sha256-audit-chain", secret)
            computed = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
            if hmac.compare_digest(computed, expected):
                return True
        return False


crypto_service = CryptoService()


class EncryptedText(TypeDecorator):
    """SQLAlchemy Text type encrypted transparently at rest with versioned AES-256-GCM."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Optional[str], dialect: Any) -> Optional[str]:
        if value is None:
            return None
        if value.startswith((TEXT_PREFIX_V1, TEXT_PREFIX_V2)):
            return value
        return crypto_service.encrypt_text(str(value))

    def process_result_value(self, value: Optional[str], dialect: Any) -> Optional[str]:
        if value is None:
            return None
        return crypto_service.decrypt_text(value)


class EncryptedJSON(TypeDecorator):
    """SQLAlchemy JSON-in-Text type encrypted transparently at rest with versioned AES-256-GCM."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Optional[str]:
        if value is None:
            return None
        serialized = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
        return crypto_service.encrypt_text(serialized)

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (dict, list)):
            return value
        if isinstance(value, str) and value == "":
            return {}
        decrypted = crypto_service.decrypt_text(value)
        if not decrypted:
            return {}
        return json.loads(decrypted)
