"""Modular, fail-closed adapter registry for future official identity providers.

Strict design guarantees:
- Zero scraping, zero authentication bypass, zero invented government API endpoints.
- Never reports an identity as government-verified from OCR, regex, QR syntax, or MRZ check digits.
- Every real provider defaults to explicitly disabled (`PROVIDER_REQUIRES_AUTHORIZATION` /
  `NOT_IMPLEMENTED`) until authorized institutional agreements and vaulted credentials exist.
- Credentials are read strictly from environment variables (never hardcoded or logged).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import os
from typing import Any, Callable, Dict, List, Optional, Protocol
import uuid


class ProviderVerificationStatus(str, Enum):
    VERIFIED_BY_AUTHORIZED_PROVIDER = "VERIFIED_BY_AUTHORIZED_PROVIDER"
    NOT_VERIFIED = "NOT_VERIFIED"
    VERIFICATION_UNAVAILABLE = "VERIFICATION_UNAVAILABLE"
    PROVIDER_REQUIRES_AUTHORIZATION = "PROVIDER_REQUIRES_AUTHORIZATION"
    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


@dataclass(frozen=True)
class ProviderRequest:
    """Redacted request envelope passed to an authorized verification adapter."""

    provider_id: str
    case_ref: str
    document_category: str
    payload_sha256: str
    timeout_seconds: float = 10.0
    max_retries: int = 1
    consent_confirmed: bool = False
    attributes: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.provider_id.strip():
            raise ValueError("provider_id is required.")
        if not self.case_ref.strip():
            raise ValueError("case_ref is required.")
        if len(self.payload_sha256) != 64:
            raise ValueError("payload_sha256 must be a 64-character hex digest.")
        if self.timeout_seconds <= 0 or self.timeout_seconds > 60:
            raise ValueError("timeout_seconds must be within (0, 60].")
        if self.max_retries < 0 or self.max_retries > 3:
            raise ValueError("max_retries must be within [0, 3].")


@dataclass(frozen=True)
class ProviderResponse:
    """Normalized provider verification outcome with explicit authority semantics."""

    provider_id: str
    status: ProviderVerificationStatus
    reference_id: str
    checked_at: str
    authoritative_verification: bool
    retryable: bool
    reason: str
    audit_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "status": self.status.value,
            "reference_id": self.reference_id,
            "checked_at": self.checked_at,
            "authoritative_verification": self.authoritative_verification,
            "retryable": self.retryable,
            "reason": self.reason,
            "audit_metadata": dict(self.audit_metadata),
        }


class OfficialVerificationProvider(Protocol):
    provider_id: str
    display_name: str
    supported_categories: tuple[str, ...]
    required_env_vars: tuple[str, ...]

    def availability(self) -> Dict[str, Any]: ...

    def verify(self, request: ProviderRequest) -> ProviderResponse: ...


class DisabledOfficialProviderAdapter:
    """Fail-closed placeholder adapter for providers pending official authorization."""

    def __init__(
        self,
        *,
        provider_id: str,
        display_name: str,
        supported_categories: tuple[str, ...],
        required_env_vars: tuple[str, ...],
        authorization_note: str,
        implemented: bool = False,
    ) -> None:
        self.provider_id = provider_id
        self.display_name = display_name
        self.supported_categories = supported_categories
        self.required_env_vars = required_env_vars
        self.authorization_note = authorization_note
        self._implemented = implemented

    def _missing_env_vars(self) -> List[str]:
        return [name for name in self.required_env_vars if not os.getenv(name, "").strip()]

    def availability(self) -> Dict[str, Any]:
        missing = self._missing_env_vars()
        enabled = self._implemented and not missing
        status = (
            ProviderVerificationStatus.VERIFICATION_UNAVAILABLE
            if enabled
            else (
                ProviderVerificationStatus.PROVIDER_REQUIRES_AUTHORIZATION
                if not missing
                else ProviderVerificationStatus.NOT_IMPLEMENTED
            )
        )
        return {
            "provider_id": self.provider_id,
            "display_name": self.display_name,
            "supported_categories": list(self.supported_categories),
            "configured": len(missing) == 0,
            "enabled": enabled,
            "missing_env_vars": missing,  # names only; never values
            "status": status.value,
            "authorization_note": self.authorization_note,
        }

    def verify(self, request: ProviderRequest) -> ProviderResponse:
        request.validate()
        ref = f"prov-{uuid.uuid4().hex[:12]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        missing = self._missing_env_vars()
        if not request.consent_confirmed:
            return ProviderResponse(
                provider_id=self.provider_id,
                status=ProviderVerificationStatus.MANUAL_REVIEW_REQUIRED,
                reference_id=ref,
                checked_at=now_iso,
                authoritative_verification=False,
                retryable=False,
                reason="Explicit owner consent is required before external provider verification.",
                audit_metadata={"payload_sha256_prefix": request.payload_sha256[:12]},
            )
        status = (
            ProviderVerificationStatus.NOT_IMPLEMENTED
            if not self._implemented
            else ProviderVerificationStatus.PROVIDER_REQUIRES_AUTHORIZATION
        )
        reason = (
            f"{self.display_name} adapter is disabled (missing credentials: {', '.join(missing)}). "
            if missing
            else f"{self.display_name} requires authorized live onboarding before verification."
        ) + self.authorization_note
        return ProviderResponse(
            provider_id=self.provider_id,
            status=status,
            reference_id=ref,
            checked_at=now_iso,
            authoritative_verification=False,
            retryable=False,
            reason=reason,
            audit_metadata={
                "payload_sha256_prefix": request.payload_sha256[:12],
                "missing_env_var_count": len(missing),
                "case_ref": request.case_ref,
            },
        )


def invoke_provider_with_retry(
    provider: OfficialVerificationProvider,
    request: ProviderRequest,
    *,
    error_mapper: Optional[Callable[[Exception], ProviderResponse]] = None,
) -> ProviderResponse:
    """Invokes a provider adapter with fail-closed timeout/error normalization and bounded retries."""
    request.validate()
    attempts = request.max_retries + 1
    last_exc: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            resp = provider.verify(request)
            if not resp.retryable or attempt == attempts:
                return resp
        except TimeoutError as exc:
            last_exc = exc
            if attempt == attempts:
                break
        except Exception as exc:
            last_exc = exc
            if error_mapper is not None:
                return error_mapper(exc)
            break

    now_iso = datetime.now(timezone.utc).isoformat()
    exc_name = type(last_exc).__name__ if last_exc is not None else "UnknownError"
    return ProviderResponse(
        provider_id=request.provider_id,
        status=ProviderVerificationStatus.VERIFICATION_UNAVAILABLE,
        reference_id=f"prov-err-{uuid.uuid4().hex[:10]}",
        checked_at=now_iso,
        authoritative_verification=False,
        retryable=True,
        reason=f"Provider verification failed closed after {attempts} attempt(s) ({exc_name}).",
        audit_metadata={
            "case_ref": request.case_ref,
            "payload_sha256_prefix": request.payload_sha256[:12],
            "error_type": exc_name,
        },
    )


class ProviderAdapterRegistry:
    """Registry managing configured official verification providers."""

    def __init__(self) -> None:
        self._providers: Dict[str, OfficialVerificationProvider] = {}

    def register(self, provider: OfficialVerificationProvider) -> None:
        self._providers[provider.provider_id] = provider

    def get(self, provider_id: str) -> Optional[OfficialVerificationProvider]:
        return self._providers.get(provider_id)

    def list_availability(self) -> List[Dict[str, Any]]:
        return [self._providers[k].availability() for k in sorted(self._providers.keys())]

    def verify(self, request: ProviderRequest) -> ProviderResponse:
        provider = self.get(request.provider_id)
        if provider is None:
            return ProviderResponse(
                provider_id=request.provider_id,
                status=ProviderVerificationStatus.NOT_IMPLEMENTED,
                reference_id=f"prov-miss-{uuid.uuid4().hex[:10]}",
                checked_at=datetime.now(timezone.utc).isoformat(),
                authoritative_verification=False,
                retryable=False,
                reason=f"No adapter registered for provider_id '{request.provider_id}'.",
                audit_metadata={"case_ref": request.case_ref},
            )
        return invoke_provider_with_retry(provider, request)


def build_default_provider_registry() -> ProviderAdapterRegistry:
    """Constructs the default fail-closed registry for all 7 target verification channels."""
    reg = ProviderAdapterRegistry()
    specs = (
        (
            "uidai_aadhaar",
            "UIDAI Authorized Aadhaar Verification",
            ("AADHAAR",),
            ("UIDAI_AUA_LICENSE_KEY", "UIDAI_KUA_ENDPOINT", "UIDAI_CLIENT_CERT_PATH"),
            "Requires authorized AUA/KUA agreement or compliant offline e-KYC XML verification.",
        ),
        (
            "pan_authorized",
            "Authorized PAN Verification Provider",
            ("PAN",),
            ("PAN_PROVIDER_ENDPOINT", "PAN_PROVIDER_API_KEY"),
            "Requires authorized Income Tax/NSDL/Protean verification agreement.",
        ),
        (
            "passport_authority",
            "Official Passport Verification Channel",
            ("PASSPORT",),
            ("PASSPORT_VERIFY_ENDPOINT", "PASSPORT_VERIFY_TOKEN"),
            "Requires authorized Ministry/agency passport verification access.",
        ),
        (
            "parivahan_dl",
            "Parivahan Driving Licence Verification",
            ("DRIVING_LICENCE",),
            ("PARIVAHAN_API_ENDPOINT", "PARIVAHAN_API_KEY"),
            "Requires authorized MoRTH/Parivahan API onboarding.",
        ),
        (
            "eci_voter_epic",
            "Election Commission Voter (EPIC) Verification",
            ("EPIC",),
            ("ECI_API_ENDPOINT", "ECI_API_KEY"),
            "Requires authorized ECI verification channel; no scraping permitted.",
        ),
        (
            "digilocker_university",
            "DigiLocker / University Issuer Verification",
            ("MARKSHEET",),
            ("DIGILOCKER_CLIENT_ID", "DIGILOCKER_CLIENT_SECRET", "DIGILOCKER_REDIRECT_URI"),
            "Requires authorized DigiLocker Requester onboarding or university issuer API.",
        ),
        (
            "icao_csca_passive_auth",
            "ICAO Doc 9303 Passive Authentication (CSCA Master List)",
            ("PASSPORT",),
            ("ICAO_MASTER_LIST_PATH", "ICAO_MLSC_ANCHOR_PATH"),
            "Requires official verified CSCA Master List, pinned MLSC anchor, and CRL policy.",
        ),
    )
    for pid, name, cats, envs, note in specs:
        reg.register(
            DisabledOfficialProviderAdapter(
                provider_id=pid,
                display_name=name,
                supported_categories=cats,
                required_env_vars=envs,
                authorization_note=note,
                implemented=False,
            )
        )
    return reg


def make_payload_sha256(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


default_provider_registry = build_default_provider_registry()
