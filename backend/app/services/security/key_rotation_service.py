import os
from collections import Counter
from typing import Any, Dict, Optional
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.core.config import settings
from app.core.crypto import crypto_service
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.user import User
from app.services.security.audit_service import audit_service
from app.services.storage.storage_service import storage_service


def _matches_rotation_scope(
    meta: Dict[str, Any],
    target_key_id: str,
    source_key_id: Optional[str] = None,
) -> bool:
    if meta.get("v") == 2 and meta.get("kid") == target_key_id:
        return False
    if source_key_id:
        src = source_key_id.strip()
        if meta.get("v") == 1 and src in ("v1", "legacy-v1", meta.get("kid")):
            return True
        return meta.get("kid") == src
    return True


class KeyRotationService:
    """Controlled key rotation status inspection and re-encryption across storage & DB records."""

    @staticmethod
    async def get_status(db: AsyncSession) -> Dict[str, Any]:
        keyring = settings.resolved_encryption_keyring()
        active_key_id = crypto_service.active_key_id()
        key_counts: Counter[str] = Counter()
        pending = {
            "cases": 0,
            "documents": 0,
            "derived_images": 0,
            "reports": 0,
            "ocr_records": 0,
            "case_analyses": 0,
            "user_mfa_secrets": 0,
        }

        case_rows = (await db.execute(text("SELECT case_id, title, summary_notes FROM cases"))).all()
        for _, c_title, c_notes in case_rows:
            if any(
                val is not None and _matches_rotation_scope(crypto_service.inspect_text_metadata(str(val)), active_key_id)
                for val in (c_title, c_notes)
            ):
                pending["cases"] += 1

        docs = (
            await db.execute(select(Document).where(Document.is_deleted.is_(False)))
        ).scalars().all()
        for doc in docs:
            if doc.storage_path and os.path.exists(doc.storage_path):
                meta = crypto_service.inspect_bytes_metadata(storage_service.read_raw_bytes(doc.storage_path))
                label = f"v{meta['v']}:{meta['kid'] or 'none'}"
                key_counts[label] += 1
                if _matches_rotation_scope(meta, active_key_id):
                    pending["documents"] += 1
            if doc.derived_path and os.path.exists(doc.derived_path):
                meta = crypto_service.inspect_bytes_metadata(storage_service.read_raw_bytes(doc.derived_path))
                if _matches_rotation_scope(meta, active_key_id):
                    pending["derived_images"] += 1

        reports = (
            await db.execute(select(ReportArtifact).where(ReportArtifact.is_deleted.is_(False)))
        ).scalars().all()
        for rep in reports:
            if rep.file_path and os.path.exists(rep.file_path):
                meta = crypto_service.inspect_bytes_metadata(storage_service.read_raw_bytes(rep.file_path))
                if _matches_rotation_scope(meta, active_key_id):
                    pending["reports"] += 1

        ocr_rows = (await db.execute(text("SELECT id, extracted_text, structured_fields FROM ocr_results"))).all()
        for _, ext_txt, struct_json in ocr_rows:
            needs = False
            for val in (ext_txt, struct_json):
                if val is not None:
                    meta = crypto_service.inspect_text_metadata(str(val))
                    if _matches_rotation_scope(meta, active_key_id):
                        needs = True
            if needs:
                pending["ocr_records"] += 1

        analysis_rows = (
            await db.execute(
                text(
                    "SELECT id, face_analysis, qr_mrz_analysis, cross_document_analysis FROM case_analyses"
                )
            )
        ).all()
        for _, face_a, qr_mrz_a, cross_doc in analysis_rows:
            if any(
                val is not None and _matches_rotation_scope(crypto_service.inspect_text_metadata(str(val)), active_key_id)
                for val in (face_a, qr_mrz_a, cross_doc)
            ):
                pending["case_analyses"] += 1

        user_rows = (
            await db.execute(text("SELECT id, totp_secret FROM users WHERE totp_secret IS NOT NULL"))
        ).all()
        for _, totp_val in user_rows:
            if totp_val is not None:
                meta = crypto_service.inspect_text_metadata(str(totp_val))
                if _matches_rotation_scope(meta, active_key_id):
                    pending["user_mfa_secrets"] += 1

        pending["total"] = sum(pending.values())
        return {
            "active_key_id": active_key_id,
            "configured_key_ids": list(keyring.keys()),
            "ciphertext_distribution": dict(key_counts),
            "pending_reencryption": pending,
        }

    @staticmethod
    async def reencrypt_all(
        db: AsyncSession,
        target_key_id: Optional[str] = None,
        source_key_id: Optional[str] = None,
        dry_run: bool = False,
        include_reports: bool = True,
        actor_user: Optional[User] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        keyring = settings.resolved_encryption_keyring()
        target = (target_key_id or crypto_service.active_key_id()).strip()
        if target not in keyring:
            raise ValueError(f"Target key identifier '{target}' is not present in configured keyring.")

        counts = {
            "cases": 0,
            "documents": 0,
            "derived_images": 0,
            "reports": 0,
            "ocr_records": 0,
            "case_analyses": 0,
            "user_mfa_secrets": 0,
            "skipped_already_current": 0,
        }

        case_rows = (await db.execute(text("SELECT case_id, title, summary_notes FROM cases"))).all()
        for cid, c_title, c_notes in case_rows:
            case_changed = False
            new_title = c_title
            new_notes = c_notes
            if c_title is not None:
                meta_t = crypto_service.inspect_text_metadata(str(c_title))
                if _matches_rotation_scope(meta_t, target, source_key_id):
                    if not dry_run:
                        new_title, _ = crypto_service.reencrypt_text(str(c_title), target_key_id=target)
                    case_changed = True
            if c_notes is not None:
                meta_n = crypto_service.inspect_text_metadata(str(c_notes))
                if _matches_rotation_scope(meta_n, target, source_key_id):
                    if not dry_run:
                        new_notes, _ = crypto_service.reencrypt_text(str(c_notes), target_key_id=target)
                    case_changed = True
            if case_changed:
                counts["cases"] += 1
                if not dry_run:
                    await db.execute(
                        text("UPDATE cases SET title = :t, summary_notes = :n WHERE case_id = :cid"),
                        {"t": new_title, "n": new_notes, "cid": cid},
                    )

        docs = (
            await db.execute(
                select(Document)
                .options(selectinload(Document.forensic_result))
                .where(Document.is_deleted.is_(False))
            )
        ).scalars().all()
        for doc in docs:
            doc_touched = False
            if doc.storage_path and os.path.exists(doc.storage_path):
                raw = storage_service.read_raw_bytes(doc.storage_path)
                meta = crypto_service.inspect_bytes_metadata(raw)
                if _matches_rotation_scope(meta, target, source_key_id):
                    if not dry_run:
                        updated, _ = crypto_service.reencrypt_bytes(raw, target_key_id=target)
                        storage_service.write_encrypted_atomic(doc.storage_path, updated)
                    counts["documents"] += 1
                    doc_touched = True
                else:
                    counts["skipped_already_current"] += 1

            if doc.derived_path and os.path.exists(doc.derived_path):
                raw_d = storage_service.read_raw_bytes(doc.derived_path)
                meta_d = crypto_service.inspect_bytes_metadata(raw_d)
                if _matches_rotation_scope(meta_d, target, source_key_id):
                    if not dry_run:
                        updated_d, _ = crypto_service.reencrypt_bytes(raw_d, target_key_id=target)
                        storage_service.write_encrypted_atomic(doc.derived_path, updated_d)
                    counts["derived_images"] += 1

            if not dry_run and doc_touched:
                doc.encryption_key_id = target

        if include_reports:
            reports = (
                await db.execute(select(ReportArtifact).where(ReportArtifact.is_deleted.is_(False)))
            ).scalars().all()
            for rep in reports:
                if rep.file_path and os.path.exists(rep.file_path):
                    raw_r = storage_service.read_raw_bytes(rep.file_path)
                    meta_r = crypto_service.inspect_bytes_metadata(raw_r)
                    if _matches_rotation_scope(meta_r, target, source_key_id):
                        if not dry_run:
                            updated_r, _ = crypto_service.reencrypt_bytes(raw_r, target_key_id=target)
                            storage_service.write_encrypted_atomic(rep.file_path, updated_r)
                            rep.encryption_key_id = target
                        counts["reports"] += 1

        ocr_rows = (await db.execute(text("SELECT id, extracted_text, structured_fields FROM ocr_results"))).all()
        for row_id, ext_txt, struct_json in ocr_rows:
            row_changed = False
            new_ext = ext_txt
            new_struct = struct_json
            if ext_txt is not None:
                meta = crypto_service.inspect_text_metadata(str(ext_txt))
                if _matches_rotation_scope(meta, target, source_key_id):
                    if not dry_run:
                        new_ext, _ = crypto_service.reencrypt_text(str(ext_txt), target_key_id=target)
                    row_changed = True
            if struct_json is not None:
                meta_s = crypto_service.inspect_text_metadata(str(struct_json))
                if _matches_rotation_scope(meta_s, target, source_key_id):
                    if not dry_run:
                        new_struct, _ = crypto_service.reencrypt_text(str(struct_json), target_key_id=target)
                    row_changed = True
            if row_changed:
                counts["ocr_records"] += 1
                if not dry_run:
                    await db.execute(
                        text(
                            "UPDATE ocr_results SET extracted_text = :ext, structured_fields = :sf WHERE id = :id"
                        ),
                        {"ext": new_ext, "sf": new_struct, "id": row_id},
                    )

        analysis_rows = (
            await db.execute(
                text(
                    "SELECT id, face_analysis, qr_mrz_analysis, cross_document_analysis FROM case_analyses"
                )
            )
        ).all()
        for row_id, face_a, qr_mrz_a, cross_doc in analysis_rows:
            row_changed = False
            new_face = face_a
            new_qr = qr_mrz_a
            new_cross = cross_doc
            if face_a is not None and _matches_rotation_scope(
                crypto_service.inspect_text_metadata(str(face_a)), target, source_key_id
            ):
                if not dry_run:
                    new_face, _ = crypto_service.reencrypt_text(str(face_a), target_key_id=target)
                row_changed = True
            if qr_mrz_a is not None and _matches_rotation_scope(
                crypto_service.inspect_text_metadata(str(qr_mrz_a)), target, source_key_id
            ):
                if not dry_run:
                    new_qr, _ = crypto_service.reencrypt_text(str(qr_mrz_a), target_key_id=target)
                row_changed = True
            if cross_doc is not None and _matches_rotation_scope(
                crypto_service.inspect_text_metadata(str(cross_doc)), target, source_key_id
            ):
                if not dry_run:
                    new_cross, _ = crypto_service.reencrypt_text(str(cross_doc), target_key_id=target)
                row_changed = True
            if row_changed:
                counts["case_analyses"] += 1
                if not dry_run:
                    await db.execute(
                        text(
                            "UPDATE case_analyses SET face_analysis = :fa, qr_mrz_analysis = :qm, cross_document_analysis = :cd WHERE id = :id"
                        ),
                        {"fa": new_face, "qm": new_qr, "cd": new_cross, "id": row_id},
                    )

        user_rows = (
            await db.execute(text("SELECT id, totp_secret FROM users WHERE totp_secret IS NOT NULL"))
        ).all()
        for row_id, totp_val in user_rows:
            meta = crypto_service.inspect_text_metadata(str(totp_val))
            if _matches_rotation_scope(meta, target, source_key_id):
                counts["user_mfa_secrets"] += 1
                if not dry_run:
                    new_totp, _ = crypto_service.reencrypt_text(str(totp_val), target_key_id=target)
                    await db.execute(
                        text("UPDATE users SET totp_secret = :val WHERE id = :id"),
                        {"val": new_totp, "id": row_id},
                    )

        if not dry_run:
            await db.commit()

        await audit_service.log_event(
            db,
            action="KEY_ROTATION_DRY_RUN" if dry_run else "KEY_ROTATION_REENCRYPT",
            user_id=actor_user.id if actor_user else "SYSTEM",
            user_name=actor_user.name if actor_user else "Key Rotation Control",
            user_role=actor_user.role if actor_user else "SYSTEM",
            resource=f"key:{target}",
            status="SUCCESS",
            ip_address=ip_address,
            details=(
                f"dry_run={dry_run}, target_key_id={target}, cases={counts['cases']}, docs={counts['documents']}, "
                f"derived={counts['derived_images']}, reports={counts['reports']}, "
                f"ocr={counts['ocr_records']}, analyses={counts['case_analyses']}, mfa={counts['user_mfa_secrets']}"
            ),
            commit=True,
        )

        return {
            "dry_run": dry_run,
            "target_key_id": target,
            "source_key_id": source_key_id,
            "reencrypted": counts,
        }


key_rotation_service = KeyRotationService()
