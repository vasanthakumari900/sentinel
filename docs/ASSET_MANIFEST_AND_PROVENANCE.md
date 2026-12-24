# SENTINEL ID — Asset Manifest, Licensing & Trust-Material Readiness (Stage 4C-2)

**Verification Date:** `2026-12-22`  
**Target Deployment Profile:** **Commercial-use compatibility**  
**Downloads Executed:** **NONE** (read-only metadata and provenance audit only)

> **Policy:** Under commercial-compatibility rules, a permissive repo license (MIT / Apache-2.0) alone does **not** clear upstream training datasets, unconsented web-scraped imagery, or biometric privacy laws (India DPDP Act 2023, GDPR, BIPA). Any candidate lacking verified commercial rights + provenance is classified `HOLD` or `REJECTED`, never `APPROVED`. This document is technical due diligence, not formal legal counsel.

---

## 1. Master Asset Manifest

| Asset Name & Purpose | Official Source | Exact Immutable Revision | Expected SHA-256 | Size | License | Training-Data Provenance | Commercial-Use Status | Download Approval | Verification Date | Intended Gitignored Location |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| **`onnx-community/CommunityForensics-DeepfakeDet-ViT-ONNX`** (`onnx/model_int8.onnx` / `model.onnx`) — *portrait* deepfake indicator candidate (NOT ID-card forgery) | `https://huggingface.co/onnx-community/CommunityForensics-DeepfakeDet-ViT-ONNX` | `PENDING_PIN` | `PENDING_LFS_VERIFY` | `~22 MB` INT8 (`~83 MB` FP32) | Code/weights `MIT`; **base dataset `OwensLab/CommunityForensics` is `CC-BY-NC-SA-4.0` (non-commercial!)** | 2.7M images across 4,803 models incl. LAION, ImageNet, CelebA, MetFaces, AFHQ, FFHQ — **commercial dataset restriction confirmed** | **`HOLD` (commercial risk — legal opinion required)** | **DENIED** | `2026-12-22` | Do not download |
| **`Deep-Fake-Detector-v2-Model-ONNX`** (`onnx/model_int8.onnx`) — *portrait* deepfake indicator only (NOT ID-card forgery) | `https://huggingface.co/onnx-community/Deep-Fake-Detector-v2-Model-ONNX` | `PENDING_PIN` *(must record 40-char commit SHA prior to download)* | `PENDING_LFS_VERIFY` *(inspect HF Git LFS pointer before download)* | `87.3 MB` *(INT8; FP32 `343 MB`)* | `Apache-2.0` *(repo weights only; verify upstream `Deepfake-vs-Real-v2` LICENSE file directly)* | Fine-tuned on `prithivMLmods/Deepfake-vs-Real-v2` (machine-readable commercial license not verified; generic web summaries conflict) atop `google/vit-base-patch16-224-in21k` (**ImageNet-21k** NC research lineage) | **`HOLD`** | **DENIED (pending legal clearance + LFS pin)** | `2026-12-22` | `backend/models/deepfake/model_int8.onnx` |
| **OpenCV Zoo YuNet** (`face_detection_yunet_2023mar.onnx`) — face detection & 5-landmark alignment only (no embeddings, no liveness) | `https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet` | `PENDING_PIN` *(pin exact Git commit SHA on approval)* | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` *(re-verify directly from LFS pointer)* | `232,589 B` | `MIT` *(weights only)* | **WIDER FACE** confirmed **`CC BY-NC-ND 4.0`** (non-commercial, no derivatives) | **`HOLD` (pending legal review of NC dataset lineage)** | **DENIED** | `2026-12-22` | `backend/models/biometric/face_detection_yunet_2023mar.onnx` |
| **OpenCV Zoo SFace** (`face_recognition_sface_2021dec.onnx`) — 128-D face embedding matcher (no liveness/PAD) | `https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface` | `PENDING_PIN` *(pin exact Git commit SHA on approval)* | `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` *(re-verify directly from LFS pointer)* | `38,696,353 B` | `Apache-2.0` *(weights only)* | **UNDISCLOSED** checkpoint lineage (SFace literature uses CASIA-WebFace / VGGFace2 / MS1M variants with research/NC or consent concerns) | **`HOLD`** | **DENIED (pending provenance resolution or commercial SDK)** | `2026-12-22` | `backend/models/biometric/face_recognition_sface_2021dec.onnx` |
| **Luxonis `MobileFaceNet-ArcFace` / `Idiap/EdgeFace-XXS`** — face embedding | Luxonis / Idiap Hugging Face | `N/A` | `N/A` | `N/A` | Non-commercial (`MS1MV1` / `CC-BY-NC-SA-4.0`) | Non-commercial research datasets | **`REJECTED`** | **DENIED** | `2026-12-22` | Do not download |
| **German BSI CSCA Master List** (`csca-germany` + Deviation List + DE CRL) — ICAO Doc 9303 Passive Auth | `https://www.bsi.bund.de/EN/Themen/Oeffentliche-Verwaltung/Open-Government-Public-Key-Infrastrukturen/CSCA/csca-node.html` | `PENDING_SNAPSHOT_DATE` *(event-driven updates)* | Anchor `10/24` self-signed SHA-256: `20:84:AE:D7:A9:91:B3:15:8E:63:AD:75:0D:3D:C3:8B:C6:C9:DC:F5:95:8F:28:D1:16:2F:49:88:4E:91:AD:A8`; link `10/24` SHA-256: `5F:28:CB:69:2F:B3:46:BA:2D:23:67:4C:87:78:F2:81:0C:24:A3:58:69:E5:B5:17:DE:3A:BD:67:D5:DB:20:BD` *(re-verify directly on `bsi.bund.de` HTTPS)* | `~1–15 MB` *(DER ZIP; verify exact size on approval)* | Commercial use permitted **with 2 mandatory rules**: (1) no advertising/marketing use; (2) no implied official cooperation/endorsement with BSI | Official German Federal Office for Information Security (`C=DE, O=bund, OU=bsi, CN=csca-germany`) | **`CONDITIONAL`** | **PENDING APPROVAL** | `2026-12-22` | `backend/trust/icao/` & `backend/trust/crl/` |
| **ICAO PKD Master List** | `https://pkddownload.icao.int/` | `N/A` | `N/A` | `~1–10 MB` | Non-commercial public terms; prohibits redistribution/derivatives without written ICAO permission | Official UN CSCA / ICAO PKD | **`REJECTED`** *(without written ICAO license)* | **DENIED** | `2026-12-22` | Do not download |
| **FantasyID (Main open portion)** — synthetic ID-document digital forgery evaluation | `https://zenodo.org/records/17063366` *(Idiap, IEEE IJCB 2025)* | Zenodo record `17063366` (`FantasyID.tgz`) | `PENDING_RECORD_CHECK` | **`2.6 GB`** | **`CC BY 4.0`** (commercial use permitted with IJCB 2025 attribution; verify archive license file on download) | Synthetic fantasy ID templates (13 languages), physically printed & recaptured with face swaps / text edits (no real PII) | **`CONDITIONAL`** | **PENDING APPROVAL** | `2026-12-22` | External evaluation dir (never committed) |
| **FantasyID-val (Validation split)** | `https://zenodo.org/records/17063494` | Zenodo record `17063494` | `N/A` | `N/A` | Strict EULA — **non-commercial research only**, permanent academic position required | Idiap validation split | **`REJECTED`** *(for commercial use)* | **DENIED** | `2026-12-22` | Do not download |
| **FairFace** — demographic fairness/bias slice audit *only* (NOT paired ID↔selfie) | `https://github.com/joojs/fairface` | `PENDING_PIN` | `PENDING_RECORD_CHECK` | `~108,501` images | `CC BY 4.0` (commercial permitted with attribution) | YFCC-100M filtered for commercial-compatible CC licenses; MTurk 3-worker consensus annotations | **`CONDITIONAL`** | **PENDING APPROVAL** | `2026-12-22` | External evaluation dir (never committed) |
| **MIDV-500 / MIDV-2020 / MIDV-Holo** | Smart Engines / Zenodo | `N/A` | `N/A` | Varies | Verify raw-asset terms / CC-BY-SA share-alike obligations | Synthetic mock IDs | **`HOLD`** | **DENIED** | `2026-12-22` | Do not download |
| **DFDC** | Meta / Kaggle | `N/A` | `N/A` | Multi-GB | Custom Meta/Kaggle terms require legal review | Paid consenting actors | **`HOLD`** | **DENIED** | `2026-12-22` | Do not download |
| **FaceForensics++, Celeb-DF, GenImage, CIFAKE, LFW, RFW, UTKFace, AgeDB, BUPT-BalancedFace** | Respective academic portals | `N/A` | `N/A` | Varies | Non-commercial / research-only / no open license | Unconsented web-scraped or NC research | **`REJECTED`** | **DENIED** | `2026-12-22` | Do not download |
| **Real eMRTD specimen `EF.SOD` + `DG1` vectors** | Authorized specimen provider / BSI TR-03105 | `N/A` | `N/A` | `N/A` | Commercial test-suite licensing / authorized acquisition | Real issuing-state signed chip objects | **`HOLD`** | **DENIED (synthetic vectors only in repo)** | `2026-12-22` | External secure vault |

---

## 2. Critical Scope Distinctions

1. **Portrait deepfake detection ≠ identity-document forgery detection.** Downscaling a full Aadhaar/PAN/Passport card to `224×224` erases microprint, kerning, MRZ, holograms, and text-splicing traces. Any ViT portrait classifier (`Deep-Fake-Detector-v2-Model-ONNX`) applies **only** as an advisory check on cropped live selfie portraits after separate clearance.
2. **Face detection ≠ biometric identity verification ≠ liveness/PAD.** `YuNet` provides bounding boxes and 5 landmarks only. Neither `YuNet` nor `SFace` detects presentation attacks (printed photo, screen replay, mask).
3. **FairFace ≠ paired ID↔selfie verification.** It supports attribute/fairness slice auditing only.
4. **Authorized proprietary data gap.** No off-the-shelf commercial-clean dataset covers **(a)** paired Indian ID card ↔ live selfie 1:1 verification, **(b)** modern 2025–2026 diffusion/flux deepfakes, or **(c)** genuine country-signed eMRTD specimen `EF.SOD`+`DG1` bundles. Real-world calibration (`calibration_manifest.json`, `calibrated_probability=True`) requires consented proprietary data under DPDP/GDPR agreements or commercially licensed vendor data/SDKs.

---

## 3. Secure Trust-Material Update & CRL Refresh Procedure (Design Only)

When the operator approves `bsi_csca_ml` and country CRLs (no automation enabled yet):

1. **Out-of-band anchor pinning (one-time & rollover):**
   - Fetch the German BSI CSCA root/link certificate fingerprints directly via an independently verified HTTPS session to `bsi.bund.de` (and cross-check via official BSI publication). Never trust an anchor solely because it is embedded inside a downloaded Master List ZIP.
   - Store the pinned anchor PEM in a read-only root-owned directory outside Git (`backend/trust/icao/mlsc_anchor.pem`, mounted `:ro` in Docker).
2. **Staged fetch & signature verification (never overwrite live store in place):**
   - Download the new Master List archive and CRLs into an isolated staging directory (no symlinks/reparse points; verified via `path_safety.py`).
   - Enforce maximum byte bounds (`MAX_MASTER_LIST_BYTES = 20 MiB`, `MAX_CRL_BYTES = 10 MiB`) and extract without path-traversal entries.
   - Validate strict DER framing, CMS `SignedData` signature, `CscaMasterList` OID (`2.23.136.1.1.2`), signer chain against the pinned anchor, and CRL signatures/AKI↔SKI match/freshness (`thisUpdate <= now <= nextUpdate`, rejecting delta CRLs) using `ICAOPassiveAuthVerifier.from_master_list(...)`.
3. **Atomic promotion & rollback:**
   - Only after verification succeeds, atomically swap the staged bundle into `/app/trust/icao` and `/app/trust/crl` (keeping the previous verified bundle for rollback).
   - Emit an audit event recording snapshot SHA-256, issuance timestamp, certificate count, CRL count, and earliest `nextUpdate`.
4. **Monitoring & fail-closed behavior:**
   - Poll weekly for Master List updates and daily for CRLs (BSI updates event-driven; foreign CSCAs require their own approved CRL distribution pipeline).
   - Alert at **30 days** and **7 days** prior to any CRL `nextUpdate` or CSCA expiry.
   - Keep `ICAO_REVOCATION_REQUIRED=true`. Any issuing country lacking a valid, fresh base CRL continues to fail closed as `REVOCATION_UNKNOWN` — never silently downgraded to verified.
   - Note: BSI's Master List covers 120+ authorities but does **not** automatically bundle CRLs for all foreign issuers.

---

## 4. Commercial Vendor Comparison (Biometrics, PAD & eMRTD Specimens)

| Vendor | Capability | Licensing & Commercial Terms | PAD / Liveness Standard | Privacy / Compliance Notes | Suitability |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Idemia** (`SmartBio®` / `WebBioServer®`) | 1:1 face match + remote IDV + passive/active PAD | Enterprise commercial contract; indemnification | ISO/IEC 30107-3 Level 1 & 2 (lab-tested) | GDPR Art. 9 / BIPA / DPDP support; enterprise DPA | High (enterprise budget) |
| **Neurotechnology** (`MegaMatcher`) | Face matching + deep-learning PAD SDK | Commercial SDK license (per-seat / server / volume) | ISO/IEC 30107-3 compliant liveness | On-prem offline deployment avoids third-party transfer | High (on-prem Docker fit) |
| **Facephi** | Passive liveness + matching SDK | Enterprise commercial SaaS / SDK | ISO/IEC 30107-3 Level 1 & 2 (fintech focus) | GDPR / EU AI Act / NIST AI RMF alignment | High (fintech/KYC fit) |
| **Cognitec** (`FaceVACS`) | Face recognition + synthetic/deepfake image analysis | Commercial enterprise SDK | ISO/IEC 30107-3 / presentation-attack & manipulation focus | On-prem deployment supported | High |
| **InsightFace Enterprise** (`contact@insightface.ai`) | Commercial offline face weights & server SDK *(do NOT use free `buffalo_l` weights commercially)* | B2B commercial agreement | Separate PAD module required — confirm contract scope | Vendor states vetted/structured commercial data governance | Medium–High (confirm PAD & dataset warranty in writing) |
| **Regula Forensics** | Document reader SDK + RFID `EF.SOD` PA + BSI Defect / ICAO Deviation Lists | Commercial SDK license | Document liveness / OVD / chip checks | On-prem offline SDK available | Best fit for genuine eMRTD PA & document verification |
| **Keesing Technologies** | Reference specimen DB (`DocumentChecker` / `Authenticator`) + verification | Commercial subscription | Template & security-feature verification | Lawful specimen reference material | Best fit for lawful specimen baselines |
| **BSI TR-03105 Parts 3.1/3.2** | Conformity test specs & test vectors for eMRTD LDS / `EF.SOD` | Public specs; commercial test-house tools licensed | Protocol conformity only | N/A | Best fit for PA parser certification |

- **Forensic risk engine manual weights/thresholds inventory (Phase 6 baseline):** Noise Inconsistency (`weight=0.0`, diagnostic only), ORB Copy-Move (`weight=0.0`, diagnostic only), ELA (`weight=0.40`, uncalibrated heuristic), QR consistency (`weight=0.30` / `0.15` cap `<= 49.0` on contradiction), MRZ check digits (`weight=0.20` non-cryptographic, cap `<= 49.0` on failure), cross-document (`weight=0.25` / `0.15`, cap `<= 49.0` on contradiction), face similarity (`weight=0.35` calibrated / `0.15` uncalibrated, cap `<= 49.0` on `NO_MATCH`), FFT synthetic heuristic (`weight=0.15`, triggers review cap). `LOW_RISK` remains blocked until independently validated identity proof is present.
