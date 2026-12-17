# SENTINEL ID — Backup, Recovery & Disaster Recovery Runbook

## 1. Critical Security Separation Rule

**Never store encryption keys inside the same archive or bucket as database or evidence backups.**

Keep the following secrets exclusively in an encrypted secret manager / HSM / offline vault with dual-custody access:
- `SECRET_KEY` (JWT signing)
- `DATA_ENCRYPTION_KEY` and `DATA_ENCRYPTION_KEYS_JSON` (versioned AES-256-GCM keyring for DB fields, evidence files, derived images, and PDF reports)
- `AUDIT_HMAC_KEY` and `AUDIT_HMAC_PREVIOUS_KEYS_JSON` (independent HMAC-SHA256 audit-chain verification keys)

Losing `DATA_ENCRYPTION_KEY` (or a retired key still referenced by existing ciphertexts) renders encrypted records permanently unreadable. Losing `AUDIT_HMAC_KEY` breaks cryptographic verification of historical audit entries.

## 2. Database Backup Procedures

### PostgreSQL 16 (Production)
```bash
# Consistent logical custom-format dump (supports selective restore and compression)
pg_dump \
  --format=custom \
  --no-owner \
  --no-privileges \
  --dbname="$DATABASE_URL" \
  --file="sentinel_pg_$(date -u +%Y%m%dT%H%M%SZ).dump"

# Generate checksum manifest
sha256sum sentinel_pg_*.dump > sentinel_pg_manifest.sha256
```
Enable continuous WAL archiving / PITR at the PostgreSQL cluster level for low RPO targets.

### SQLite (Local / Single-Node Evaluation Only)
Use the online backup API utility (never raw `cp` while the app is writing):
```bash
python backend/scripts/backup_verify.py backup \
  --db backend/sentinel.db \
  --storage backend/storage \
  --out backups/sentinel_backup_YYYYMMDD
```
This script verifies `PRAGMA integrity_check`, skips `.env` and `.dev_*` key files, copies encrypted storage artifacts, and writes `manifest.json` with SHA-256 digests and sizes.

### Redis
Redis stores ephemeral sliding-window rate-limit counters only (`appendonly yes` enabled in `docker-compose.yml`). Losing Redis data does not lose identity cases, evidence, or audit history; restart Redis and verify `/health/ready`.

## 3. Evidence Storage Backup

Back up `/app/storage` (`evidence/`, `derived/`, `reports/`). Files are AES-256-GCM encrypted at rest with versioned key IDs (`k1`, `k2`, ...). Confirm backup object immutability (Object Lock / WORM) where required by policy, while remembering **legal hold and retention expiry compliance**: expired evidence purged under retention policies must also expire from rotating backup snapshots on your documented retention schedule.

## 4. Verification & Isolated Restore Drill

Always verify backups regularly against an **isolated, empty target environment** — never overwrite production data during a drill.

### SQLite Tool Verification
```bash
python backend/scripts/backup_verify.py verify --backup-dir backups/sentinel_backup_YYYYMMDD
python backend/scripts/backup_verify.py restore \
  --backup-dir backups/sentinel_backup_YYYYMMDD \
  --target-dir /tmp/sentinel_restore_drill
```
Then run read-only schema drift detection:
```bash
python backend/scripts/check_schema_drift.py \
  --database-url "sqlite:////tmp/sentinel_restore_drill/database.sqlite"
```

### PostgreSQL Restore Drill
```bash
createdb sentinel_restore_drill
pg_restore --no-owner --no-privileges --dbname="sentinel_restore_drill" sentinel_pg_*.dump
python backend/scripts/check_schema_drift.py \
  --database-url "postgresql+psycopg2://user:pass@host:5432/sentinel_restore_drill"
```
Verify:
1. Row counts match pre-backup snapshot (`cases`, `documents`, `audit_logs`, `blockchain_records`, `biometric_consent_events`).
2. `GET /api/v1/audit/verify-chain` passes (`chain_status: VERIFIED` or matches pinned legacy anchor state).
3. `GET /api/v1/blockchain/verify-chain` passes.
4. Decryption spot-check succeeds against a known test record using the vaulted keyring.
5. `GET /health/ready` returns HTTP `200`.

## 5. Retention & Legal Hold Interactions

- Restoring a database from an older snapshot **must not silently resurrect purged evidence or re-grant withdrawn biometric consent**.
- Before re-enabling traffic after a restore, cross-check the latest offline audit export / erasure register and re-apply any withdrawals or completed purges recorded after the snapshot timestamp.
