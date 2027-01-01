# SENTINEL ID — Ten-Day Development History & Change Inventory

**Document Version:** `2.0.0-arch`
**Generated:** `2027-01-01`
**Active Branch:** `3d-design-website` (`0` ahead / `0` behind `origin/3d-design-website`)
**Baseline HEAD Commit:** `57a5b132ab819a5ce15e1e8065ae13daf81e163b`
**Source Branch Preserved:** `phase-5-evidence-based-trust-score` (`315e08424a61dead3b1b1d85adc1b8a21dca1636`)
**Audit Window:** `2026-12-22` to `2027-01-01` (actual commits span `2026-12-24` to `2026-12-31`, plus uncommitted local improvements on `2027-01-01`).

> [!NOTE]
> All commit hashes, dates, file lists, and line deltas below are extracted directly from Git history and working-tree status. No secrets, `.env` contents, databases, storage artifacts, or personal documents are included.

---

## 1. Chronological Development Timeline

| Date | Commit / State | Title | Diff Summary | Status |
| --- | --- | --- | --- | --- |
| `2026-12-24` | `f86988d` | Complete SENTINEL UI theme and synchronize verified project changes | 81 files changed, 9960 insertions(+), 1158 deletions(-) | Committed & Pushed |
| `2026-12-25` | `d45404c` | Finalize V9 security verification and project checkpoint | 4 files changed, 381 insertions(+), 4 deletions(-) | Committed & Pushed |
| `2026-12-25` | `6acaaa1` | Add free-tier deployment profile | 4 files changed, 254 insertions(+), 19 deletions(-) | Committed & Pushed |
| `2026-12-25` | `1894e20` | Revert "Add free-tier deployment profile" | 4 files changed, 19 insertions(+), 254 deletions(-) | Committed & Pushed |
| `2026-12-27` | `bf3b330` | feat: integrate SENTINEL ID enterprise screening and email OTP security | 108 files changed, 17123 insertions(+), 584 deletions(-) | Committed & Pushed |
| `2026-12-28` | `2b5e51d` | feat: add public customer registration and secure OTP authentication | 42 files changed, 3463 insertions(+), 359 deletions(-) | Committed & Pushed |
| `2026-12-28` | `c37c8e8` | feat: finalize SENTINEL ID UI modernization and E2E migration | 43 files changed, 1481 insertions(+), 514 deletions(-) | Committed & Pushed |
| `2026-12-29` | `c024cea` | feat(sentinel): complete AURELION UI and evidence-based trust improvements | 64 files changed, 4614 insertions(+), 1828 deletions(-) | Committed & Pushed |
| `2026-12-29` | `cb9144e` | feat(sentinel): complete staff demo readiness and security improvements | 30 files changed, 3327 insertions(+), 31 deletions(-) | Committed & Pushed |
| `2026-12-30` | `315e084` | feat(frontend): complete AURELION 3D transformation and final visual QA fixes | 43 files changed, 5581 insertions(+), 617 deletions(-) | Committed & Pushed |
| `2026-12-31` | `57a5b13` | feat: release AURELION 3D intelligence facility experience | 58 files changed, 6454 insertions(+), 868 deletions(-) | Committed & Pushed |
| `2027-01-01` | `UNCOMMITTED` | AURELION 3D facility refinement, navigation perf & room cache, filename persistence/search, scoped API key management, mobile HUD & form alignment | 25 modified tracked (+1,438 / -667) + 9 new feature/test files | Local / Uncommitted (`0` staged) |

---

## 2. Major Improvements Achieved (10-Day Window)

1. **Enterprise Email OTP & Public Customer Auth (`2026-12-27` – `2026-12-28`, `bf3b330`, `2b5e51d`):** Introduced `login_challenges`, `customer_accounts`, and `password_reset_tokens` (migrations `0006` & `0007`), six-digit CSPRNG email OTP via TLS SMTP, TOTP chaining, public `/register`, `/forgot-password`, and `/reset-password` flows.
2. **UI Modernization & E2E Migration (`2026-12-28`, `c37c8e8`):** Upgraded dashboard, screening, settings, and auth UX into Midnight Security styling and migrated Playwright E2E specs to OTP login helpers.
3. **AURELION Identity & Evidence-Based Trust Improvements (`2026-12-29`, `c024cea`, `cb9144e`):** Improved document classification, OCR field extraction (incl. EPIC/marksheet), forensics disclosures, and staff-demonstration readiness.
4. **AURELION 3D Transformation & Persistent 3D Facility (`2026-12-30` – `2026-12-31`, `315e084`, `57a5b13`):** Built the persistent full-viewport Three.js `0.188.0` intelligence facility with 8 interactive rooms, real authenticated document/ELA texture plates, Trust Chamber functional state merging (`roomSliceMerge.ts`), and Classic 2D View fallback.
5. **Uncommitted Refinement & Backend Feature Cycle (`2027-01-01`, local on `3d-design-website`):**
   - **Room Refinement:** Architectural 5-wall Command Centre, removed floating decorative geometry, restrained bloom (`0.05`, threshold `0.98`).
   - **Performance:** In-flight GET dedupe + opt-in TTL caching + mutation/logout invalidation (`api.ts`), idle-settle bloom throttling (`0` idle frames), `tick` TDZ fix, `hudModeRef` transition fix, lazy-loaded modals/panels, **LRU 12-room cache + 1-frame cold-mount yield + `requestIdleCallback` adjacent preloader** (`buildMs: 0 ms`, repeat `mountMs: 1.8 ms` Ledger/Forensics, `6.5 ms` Analytics, `27.7 ms` Dashboard).
   - **Filename Persistence & Search:** `cases.py` search now matches non-deleted `Document.original_filename`; shared `documentDisplay.ts` surfaces original filename(s) in Dashboard, History table, `Archive Blade Focus`, 3D blades, and Screening Details (`storage_path` never exposed).
   - **Scoped API Key Management:** Added `api_keys` ORM model, migration `0008_api_keys.py` (Alembic 1.19.1 `0007 → 0008 → 0007 → 0008` verified on disposable DB), keyed HMAC-SHA256 hashing, prefix lookup + `compare_digest`, RBAC scopes, expiry, revocation, atomic regeneration, per-key rate limit, `sid_live_*` log redaction, audit trail, `/api/v1/integrations/status` foundation probe, and Settings UI panel.
   - **UI Corrections:** Fixed invalid Tailwind `/92` and `/88` opacities (`Navbar.tsx`, `Card.tsx`), aligned API key form inputs (`top: 342 / bottom: 378 / height: 36`, single-line `13px` labels), and replaced mobile floating pill gaps with solid frosted safe-area header/dock bars (`overflow: false` at `390×844`).

---

## 3. Uncommitted Local Working-Tree File Inventory (`2027-01-01`)

| File Path | Change Type | Purpose | Verification |
| --- | --- | --- | --- |
| `SENTINEL_FINAL_COMPLETION_REPORT.md` | Untracked (New) | Working-tree change on `3d-design-website` | Pre-existing local doc/note (preserved) |
| `SENTINEL_PHASE_6_TO_10_FINAL_REPORT.md` | Untracked (New) | Working-tree change on `3d-design-website` | Pre-existing local doc/note (preserved) |
| `SENTINEL_VSCODE_HANDOVER.md` | Untracked (New) | Working-tree change on `3d-design-website` | Pre-existing local doc/note (preserved) |
| `STAGE_A_INVESTIGATION_REPORT.md` | Untracked (New) | Working-tree change on `3d-design-website` | Pre-existing local doc/note (preserved) |
| `backend/alembic/versions/0008_api_keys.py` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/api/v1/api_keys.py` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/api/v1/cases.py` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/main.py` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/models/__init__.py` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/models/api_key.py` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/schemas/api_key.py` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/services/security/api_key_service.py` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/services/security/pii_redactor.py` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/tests/test_api_keys_and_filenames.py` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `backend/app/tests/test_production_readiness.py` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `docs/GITHUB_RELEASE_READINESS_REPORT.md` | Untracked (New) | Working-tree change on `3d-design-website` | Pre-existing local doc/note (preserved) |
| `frontend/AGENTS.md` | Untracked (New) | Working-tree change on `3d-design-website` | Pre-existing local doc/note (preserved) |
| `frontend/package.json` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/app/analytics/page.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/app/audit/page.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/app/dashboard/page.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/app/history/page.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/app/ledger/page.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/app/screening/[caseId]/page.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/app/settings/page.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/ApiKeyManagementPanel.tsx` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/Navbar.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/three/DocumentInspectionLabScene.tsx` | Untracked (New) | Working-tree change on `3d-design-website` | Unused legacy 3D prototype (preserved, excluded) |
| `frontend/src/components/three/EvidenceGraphScene.tsx` | Untracked (New) | Working-tree change on `3d-design-website` | Unused legacy 3D prototype (preserved, excluded) |
| `frontend/src/components/three/HashVerificationScene.tsx` | Untracked (New) | Working-tree change on `3d-design-website` | Unused legacy 3D prototype (preserved, excluded) |
| `frontend/src/components/three/InvestigationTimelineScene.tsx` | Untracked (New) | Working-tree change on `3d-design-website` | Unused legacy 3D prototype (preserved, excluded) |
| `frontend/src/components/three/SecurityConsoleScene.tsx` | Untracked (New) | Working-tree change on `3d-design-website` | Unused legacy 3D prototype (preserved, excluded) |
| `frontend/src/components/ui/Card.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/world/FacilityWorldCanvas.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/world/FacilityWorldContext.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/world/SpatialHUD.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/world/SpatialWorkspaceLayout.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/world/facilityMaterials.ts` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/world/facilityRooms.ts` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/components/world/types.ts` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/lib/api.ts` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/lib/auth-context.tsx` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/lib/documentDisplay.test.ts` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/lib/documentDisplay.ts` | Untracked (New) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |
| `frontend/src/lib/types.ts` | Modified (`M`) | Working-tree change on `3d-design-website` | Verified in 2027-01-01 suite |

---

## 4. Testing & Verification History (Exact Runs — Not Combined)

| Date | Suite | Exact Result | Notes |
| --- | --- | --- | --- |
| `2027-01-01` (pre-cache cycle) | Backend `pytest -q` (full isolated) | `509 passed, 6 skipped, 1 failed` | Hardcoded expected table count `22` → `23` after adding `api_keys` |
| `2027-01-01` (targeted fix) | `test_production_readiness.py` drift test | `1 passed` | Updated expected table count to `23` |
| `2027-01-01` (final) | Backend `pytest -q` (full isolated) | **`510 passed, 6 skipped, 42 warnings, 0 failed`** | Runtime: `482.60s` (`0:08:02`); zero protected DB writes |
| `2027-01-01` (final) | Alembic `0008_api_keys` (global `alembic 1.19.1`) | **PASSED** (`0007 → 0008 → 0007 → 0008`) | Disposable SQLite DB; 15 cols, 6 indexes, user record preserved |
| `2027-01-01` (final) | Frontend `tsc --noEmit` / `eslint` | **`0` errors / `0` warnings** | Verified after room cache & mobile HUD edits |
| `2027-01-01` (final) | Frontend `npm test` (`node --test`) | **`46/46` passed** | Includes 3 new `documentDisplay.test.ts` cases |
| `2027-01-01` (final) | Frontend `npm run build` | **`17/17` routes** | Next.js 16.5.1 Turbopack production build |
| `2027-01-01` (final) | Playwright QA (`qa_opt_verification.py`, SwiftShader) | **`exit 0`**, `0` console/page/CSP/HTTP errors | 17 hops, `1` persistent `<canvas>`, `18` cache hits, `8` preloads, `22→22 MB` heap, `sameBaseline: true`, `overflow: false` |
| `2027-01-01` (live) | Localhost HTTP probes | `FE_ROOT=200`, `FE_LOGIN=200`, `BE_READY=200` | `:3000` prod Next.js + `:8000` demo FastAPI |

---

## 5. Known Limitations of Historical Records

- Commits prior to `2026-12-24` (`e9323bc` on `2026-12-18` and earlier) lie outside the 10-day window (`2026-12-22` → `2027-01-01`) and are listed only as baseline context.
- Exact hour-by-hour activity between commits cannot be reconstructed from Git alone; timeline entries reflect actual commit timestamps and verified `2027-01-01` local checks.
- Full commit-by-commit file listings for all 11 commits are summarized in `SENTINEL_ID_TECHNICAL_FILE_INVENTORY.csv`.

### Per-Commit File Counts (10-Day Window)

- **`f86988d` (2026-12-24):** Complete SENTINEL UI theme and synchronize verified project changes — `81` files touched (`81 files changed, 9960 insertions(+), 1158 deletions(-)`)
- **`d45404c` (2026-12-25):** Finalize V9 security verification and project checkpoint — `4` files touched (`4 files changed, 381 insertions(+), 4 deletions(-)`)
- **`6acaaa1` (2026-12-25):** Add free-tier deployment profile — `4` files touched (`4 files changed, 254 insertions(+), 19 deletions(-)`)
- **`1894e20` (2026-12-25):** Revert "Add free-tier deployment profile" — `4` files touched (`4 files changed, 19 insertions(+), 254 deletions(-)`)
- **`bf3b330` (2026-12-27):** feat: integrate SENTINEL ID enterprise screening and email OTP security — `108` files touched (`108 files changed, 17123 insertions(+), 584 deletions(-)`)
- **`2b5e51d` (2026-12-28):** feat: add public customer registration and secure OTP authentication — `42` files touched (`42 files changed, 3463 insertions(+), 359 deletions(-)`)
- **`c37c8e8` (2026-12-28):** feat: finalize SENTINEL ID UI modernization and E2E migration — `43` files touched (`43 files changed, 1481 insertions(+), 514 deletions(-)`)
- **`c024cea` (2026-12-29):** feat(sentinel): complete AURELION UI and evidence-based trust improvements — `64` files touched (`64 files changed, 4614 insertions(+), 1828 deletions(-)`)
- **`cb9144e` (2026-12-29):** feat(sentinel): complete staff demo readiness and security improvements — `30` files touched (`30 files changed, 3327 insertions(+), 31 deletions(-)`)
- **`315e084` (2026-12-30):** feat(frontend): complete AURELION 3D transformation and final visual QA fixes — `43` files touched (`43 files changed, 5581 insertions(+), 617 deletions(-)`)
- **`57a5b13` (2026-12-31):** feat: release AURELION 3D intelligence facility experience — `58` files touched (`58 files changed, 6454 insertions(+), 868 deletions(-)`)
