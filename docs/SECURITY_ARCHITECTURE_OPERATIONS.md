# SENTINEL ID — Key Management, Retention & Secure Deletion Operations

## 1. Key Separation & Rotation Architecture

SENTINEL ID enforces strict cryptographic separation between authentication, data-at-rest encryption, and tamper-evident audit integrity:

| Environment Variable | Purpose | Production Requirements |
|---|---|---|
| `SECRET_KEY` | JWT access & refresh token signing | Minimum 32 random chars; distinct from all other keys. |
| `DATA_ENCRYPTION_KEY` / `DATA_ENCRYPTION_KEYS_JSON` | Document files, derived heatmaps, PDF dossiers, `EncryptedText` / `EncryptedJSON` DB columns | Minimum 32 random chars per key ID (`^[A-Za-z0-9_-]{1,32}$`). Derived via HKDF-SHA256 (`kdf=HKDF-SHA256`, `AES-256-GCM`). |
| `ENCRYPTION_ACTIVE_KEY_ID` | Active DEK identifier (`v2` ciphertext metadata `kid`) | Must exist in `DATA_ENCRYPTION_KEY` / `DATA_ENCRYPTION_KEYS_JSON`. |
| `AUDIT_HMAC_KEY` | Independent HMAC-SHA256 signing key for `audit_logs` & `blockchain_records` chains | **Required (`>= 32` chars) in production.** Startup rejects matching `DATA_ENCRYPTION_KEY`, keyring values, or `SECRET_KEY`. |
| `AUDIT_HMAC_PREVIOUS_KEYS_JSON` | Retired audit HMAC keys retained solely for historical chain verification | Optional JSON array/object (`>= 32` chars each). Never used for new signatures. |

### Backup and Recovery Requirements
1. **Separate Custody:** Store backups of `SECRET_KEY`, `DATA_ENCRYPTION_KEYS_JSON`, `AUDIT_HMAC_KEY`, and `AUDIT_HMAC_PREVIOUS_KEYS_JSON` inside a dedicated secret manager / KMS / offline encrypted HSM backup vault—**never** inside source code repositories, container images, or the same storage account as database/evidence backups.
2. **Versioned Retention During Rotation:** Before retiring a previous DEK identifier (e.g., `k1` after rotating `ENCRYPTION_ACTIVE_KEY_ID=k2`), run `GET /api/v1/security/keys/status` and `POST /api/v1/security/keys/reencrypt` until `pending_reencryption.total == 0` across storage files and DB ciphertext columns. Retain the retired key in encrypted offline escrow until all cold DB/filesystem backups containing `k1` ciphertexts have expired.
3. **Audit Chain Preservation:** Because `AUDIT_HMAC_KEY` is independent of `DATA_ENCRYPTION_KEY`, rotating or retiring document encryption keys does **not** invalidate historical audit or ledger records. If `AUDIT_HMAC_KEY` itself is rotated, move the prior key into `AUDIT_HMAC_PREVIOUS_KEYS_JSON` so `GET /api/v1/audit/verify-chain` continues verifying historical entries.
4. **Recovery Procedure:** Restore database + encrypted evidence volume first, mount the corresponding versioned key bundle from escrow into runtime secrets (`DATA_ENCRYPTION_KEYS_JSON`, `AUDIT_HMAC_KEY`, `AUDIT_HMAC_PREVIOUS_KEYS_JSON`), boot the backend, and verify `GET /api/v1/audit/verify-chain`, `GET /api/v1/blockchain/verify-chain`, and `GET /api/v1/security/keys/status`.

### Legacy Audit History and Canonicalization

The one-time legacy-history anchor is pinned to the verified pre-migration backup containing 12 unchained audit rows and a 94-entry HMAC chain. Its expected legacy-row snapshot fingerprint is `65ea90c81f7b6b6b47c07e3ad74e83b8c899b21f19b922ae1c73b0661b248936`; its expected chained-prefix snapshot fingerprint is `1396aaf8ed0f9b0157ee7f117cd4b7fde8fa2042ee342278738a5d6e0a837faa`. Startup compares deterministic full-row snapshots to these pinned values before anchoring; these SHA-256 values are snapshot checksums, not audit-entry hashes, and do not establish the historical authenticity of unchained records. A mismatch or missing expected history fails closed. This is intentionally deployment-specific: do not update the pinned values to accept another database without independently reviewing it against its own verified backup. Other databases with pre-v2 audit entries but no matching anchor also fail verification until their history is explicitly reviewed; empty databases and chains containing only v2 entries are unaffected.

Existing chained rows with no `canonical_version` retain their original canonicalization and HMACs. Their previously unsigned attribution fields are protected from the anchoring point by an attribution snapshot included in the newly HMAC-signed anchor event. New entries use canonicalization version 2, which signs `user_name`, `user_role`, and `ip_address` along with the existing fields. Legacy rows remain `ANCHORED_UNVERIFIED`; they are not retroactively cryptographically verified.

---

## 2. Database Field Encryption Classification

| Model & Column | Classification | Protection |
|---|---|---|
| `ScreeningCase.title` | Sensitive (may contain applicant name/ID) | Encrypted at rest (`EncryptedText`) |
| `ScreeningCase.summary_notes` | Sensitive (investigative free-text notes) | Encrypted at rest (`EncryptedText`) |
| `CaseAnalysis.qr_mrz_analysis` | Sensitive (Aadhaar XML UID/DOB/name, ICAO MRZ lines) | Encrypted at rest (`EncryptedJSON`) |
| `CaseAnalysis.face_analysis` | Sensitive (biometric detection boxes & similarity metadata) | Encrypted at rest (`EncryptedJSON`) |
| `CaseAnalysis.cross_document_analysis` | Sensitive (cross-document extracted identity values) | Encrypted at rest (`EncryptedJSON`) |
| `OCRResult.extracted_text`, `structured_fields` | Sensitive (extracted OCR text & PII fields) | Encrypted at rest (`EncryptedText` / `EncryptedJSON`) |
| `User.totp_secret` | Sensitive MFA credential | Encrypted at rest (`EncryptedText`) |
| `DocumentForensic` scalar/region metrics | Non-PII pixel/signal telemetry (`ela_score`, `noise_variance`, coordinates) | Plain DB types (`ela_heatmap_path` cleared on deletion) |

---

## 3. Multi-Worker Retention Scheduler Coordination

Scheduled retention purges coordinate across multiple workers via the database-backed lease table `scheduler_locks`:
- Workers atomically acquire the singleton `"retention_purge"` lock with bounded `locked_until` TTL (`RETENTION_LOCK_LEASE_SECONDS`).
- Successful runs record `last_run_status = "SUCCEEDED"` and enforce `next_eligible_at` cooldown (`RETENTION_JOB_INTERVAL_SECONDS`) so peer workers do not execute duplicate purge cycles.
- Failed runs roll back incomplete work, clear the lease, increment `consecutive_failures`, record a redacted error summary, and schedule bounded exponential retry backoff (`RETENTION_RETRY_DELAY_SECONDS`).
- Crashed workers automatically recover once `locked_until` expires.
- Alternatively, deployments using an external orchestrator (Kubernetes `CronJob`) may set `RETENTION_JOB_ENABLED=false` and call `POST /api/v1/retention/purge` on schedule.

---

## 4. Secure Deletion Limitations & Production Cryptographic-Erasure Strategy

### Why Overwrite-Before-Unlink Cannot Guarantee Physical Erasure
`StorageService.secure_delete_file` performs best-effort random/zero overwrites + `fsync` before unlinking files on disk. However, **physical media erasure cannot be guaranteed** at the application layer on modern infrastructure because:
- **SSDs / NVMe Flash Drives:** Flash Translation Layer (FTL) wear-leveling writes new blocks to fresh physical pages rather than overwriting old NAND cells in place.
- **Copy-on-Write (CoW) Filesystems & Hypervisors:** Filesystems such as ZFS/Btrfs/APFS and virtualized block stores allocate new blocks on write, leaving unreferenced prior extents intact until garbage collection/TRIM.
- **Cloud Block / Object Storage & Snapshots:** Cloud volumes (EBS, Azure Disks, Persistent Disks) replicate blocks across distributed nodes and retain prior states inside volume snapshots, VM backups, or replicated object versions.

### Required Production Cryptographic-Erasure (Crypto-Shredding) Strategy
To achieve verifiable irreversible erasure in production deployments:
1. **Confidentiality via KMS/Cloud Volume Encryption:** Run `storage/evidence`, `storage/derived`, `storage/reports`, and PostgreSQL data directories on full-disk/volume encryption backed by customer-managed KMS keys, layered underneath SENTINEL ID's AES-256-GCM application encryption.
2. **Per-Retention-Epoch / Per-Tenant DEKs:** Rotate `ENCRYPTION_ACTIVE_KEY_ID` on a scheduled cadence matching retention buckets (e.g., monthly/quarterly keys) so expired retention epochs hold no active live records after valid/held records are re-encrypted forward to newer keys.
3. **Key Destruction as Erasure:** Once `GET /api/v1/security/keys/status` confirms zero active/legal-hold records depend on a retired DEK epoch and snapshot retention windows have elapsed, destroy the retired key version in the KMS/HSM—rendering any residual blocks or historical cloud snapshots mathematically unrecoverable.
4. **Snapshot Lifecycle Alignment:** Align database/disk backup snapshot TTLs strictly with statutory retention maximums and isolate legal-hold cases prior to snapshot expiration.
