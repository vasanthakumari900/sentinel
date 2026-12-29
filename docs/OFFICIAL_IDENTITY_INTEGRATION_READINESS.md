# SENTINEL ID — Official Identity Integration Readiness (Area 4)

**Date:** `2026-12-29`  
**Status:** **`ADAPTER READY`** *(zero live government endpoints, zero scraping, zero fabricated verification)*

---

## 1. Modular Registry (`backend/app/services/ai/official_provider_adapters.py`)
All 7 target verification channels are registered in `build_default_provider_registry()` using fail-closed `DisabledOfficialProviderAdapter` instances:

| Provider ID | Channel | Category | Required Env Vars *(names only)* | Status |
| :--- | :--- | :--- | :--- | :---: |
| `uidai_aadhaar` | UIDAI Authorized Aadhaar Verification | `AADHAAR` | `UIDAI_AUA_LICENSE_KEY`, `UIDAI_KUA_ENDPOINT`, `UIDAI_CLIENT_CERT_PATH` | `NOT_IMPLEMENTED` (disabled) |
| `pan_authorized` | Authorized PAN Verification Provider | `PAN` | `PAN_PROVIDER_ENDPOINT`, `PAN_PROVIDER_API_KEY` | `NOT_IMPLEMENTED` (disabled) |
| `passport_authority` | Official Passport Verification Channel | `PASSPORT` | `PASSPORT_VERIFY_ENDPOINT`, `PASSPORT_VERIFY_TOKEN` | `NOT_IMPLEMENTED` (disabled) |
| `parivahan_dl` | Parivahan Driving Licence Verification | `DRIVING_LICENCE` | `PARIVAHAN_API_ENDPOINT`, `PARIVAHAN_API_KEY` | `NOT_IMPLEMENTED` (disabled) |
| `eci_voter_epic` | Election Commission Voter (EPIC) | `EPIC` | `ECI_API_ENDPOINT`, `ECI_API_KEY` | `NOT_IMPLEMENTED` (disabled) |
| `digilocker_university` | DigiLocker / University Issuer API | `MARKSHEET` | `DIGILOCKER_CLIENT_ID`, `DIGILOCKER_CLIENT_SECRET`, `DIGILOCKER_REDIRECT_URI` | `NOT_IMPLEMENTED` (disabled) |
| `icao_csca_passive_auth` | ICAO Doc 9303 Passive Auth (CSCA) | `PASSPORT` | `ICAO_MASTER_LIST_PATH`, `ICAO_MLSC_ANCHOR_PATH` | `NOT_IMPLEMENTED` (disabled) |

## 2. Standardized Contract & Safety Guarantees
- **Statuses (`ProviderVerificationStatus`):** `VERIFIED_BY_AUTHORIZED_PROVIDER`, `NOT_VERIFIED`, `VERIFICATION_UNAVAILABLE`, `PROVIDER_REQUIRES_AUTHORIZATION`, `MANUAL_REVIEW_REQUIRED`, `NOT_IMPLEMENTED`.
- **Fail-closed guarantees:**
  - Missing `consent_confirmed=True` immediately returns `MANUAL_REVIEW_REQUIRED` (`authoritative_verification=False`).
  - Missing credentials or unimplemented adapter returns `NOT_IMPLEMENTED` / `PROVIDER_REQUIRES_AUTHORIZATION` (`authoritative_verification=False`).
  - Credential values are never hardcoded or logged (`availability()` lists env-var *names* only).
  - Bounded timeout (`(0, 60]s`) and retry helper (`invoke_provider_with_retry`, max `3` retries) normalize failures to `VERIFICATION_UNAVAILABLE`.
- **Existing crypto module reused:** `integration_interfaces.py` (`StandardPKIPassiveAuthVerifier`, `ONNXSyntheticMediaAdapter`, `get_configured_icao_verifier`) remains intact alongside the new registry.
- **Verification:** Covered by mock-provider, timeout, retry, consent-gate, and disabled-registry unit tests in `backend/app/tests/test_area1_to_7_completion.py`.
