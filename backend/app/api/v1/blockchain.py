from typing import List
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, get_current_user, require_role
from app.core.config import settings
from app.database.session import get_db
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.user import User, UserRole
from app.schemas.blockchain import BlockchainRecordResponse, IntegrityVerifyRequest, IntegrityVerifyResponse
from app.services.blockchain.ledger_service import ledger_service
from app.services.security.audit_service import audit_service
from app.services.security.file_validator import calculate_sha256, read_upload_bounded
from app.services.security.pii_redactor import sanitize_audit_text

router = APIRouter(prefix="/blockchain", tags=["Internal Integrity Ledger"])


@router.get("/records", response_model=List[BlockchainRecordResponse])
async def list_ledger_records(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(BlockchainRecord).order_by(desc(BlockchainRecord.timestamp))
    if current_user.role != UserRole.ADMINISTRATOR.value:
        allowed_cases = select(ScreeningCase.case_id).where(
            or_(
                ScreeningCase.created_by == current_user.id,
                ScreeningCase.assigned_to == current_user.id,
            )
        )
        stmt = stmt.where(BlockchainRecord.case_reference.in_(allowed_cases))
    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/verify-hash", response_model=IntegrityVerifyResponse)
async def verify_hash(
    verify_req: IntegrityVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await ledger_service.verify_hash_integrity(db, verify_req.sha256_hash)
    await audit_service.log_event(
        db,
        action="VERIFY_DOCUMENT_HASH",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=verify_req.sha256_hash[:16],
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Hash verification result: {res['status']}",
        commit=True,
    )
    return IntegrityVerifyResponse(
        sha256_hash=verify_req.sha256_hash,
        status=res["status"],
        record=res["record"],
        message=res["message"],
    )


@router.post("/verify-file", response_model=IntegrityVerifyResponse)
async def verify_uploaded_file(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    content = await read_upload_bounded(file, max_bytes)
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    sha256_hash = calculate_sha256(content)
    res = await ledger_service.verify_hash_integrity(db, sha256_hash)
    await audit_service.log_event(
        db,
        action="VERIFY_DOCUMENT_FILE",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=sha256_hash[:16],
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"File hash verification result: {res['status']}",
        commit=True,
    )
    return IntegrityVerifyResponse(
        sha256_hash=sha256_hash,
        status=res["status"],
        record=res["record"],
        message=res["message"],
    )


@router.get("/verify-chain")
async def verify_ledger_chain(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    return await ledger_service.verify_chain(db)


@router.get("/status")
async def get_blockchain_status(current_user: User = Depends(get_current_user)):
    raw_rpc_url = (settings.BLOCKCHAIN_RPC_URL or "").strip()
    rpc_configured = bool(raw_rpc_url)
    external_implemented = ledger_service.is_external_anchoring_implemented()
    ledger_type = "SENTINEL_INTERNAL_HASH_CHAIN"

    if rpc_configured and not external_implemented:
        notes = (
            "External RPC URL is configured, but external blockchain anchoring and transaction "
            "broadcasting are NOT IMPLEMENTED in this version. Entries are written only to the "
            "internal database SHA-256 / HMAC-SHA256 hash chain (NOT ANCHORED externally)."
        )
    elif external_implemented:
        notes = "External anchoring implementation available; inspect per-record store status for confirmation."
    else:
        notes = (
            "Operating internal sequential database integrity ledger. No external blockchain RPC is "
            "configured and external anchoring is NOT IMPLEMENTED."
        )

    safe_rpc_endpoint = sanitize_audit_text(raw_rpc_url, max_len=300) if rpc_configured else "INTERNAL_DB_ONLY"

    return {
        "status": "ONLINE",
        "ledger_type": ledger_type,
        "rpc_configured": rpc_configured,
        "rpc_endpoint": safe_rpc_endpoint,
        "contract_address": settings.BLOCKCHAIN_CONTRACT_ADDRESS,
        "external_anchoring_implemented": external_implemented,
        "external_anchoring_status": "NOT_IMPLEMENTED" if not external_implemented else "AVAILABLE",
        "external_tx_created": False,
        "anchoring_mode": "INTERNAL_DB_HASH_CHAIN_ONLY",
        "cryptographic_algorithm": (
            "SHA-256 file byte fingerprints + HMAC-SHA256 sequential record chain "
            "+ SHA-256 canonical block reference identifiers"
        ),
        "fingerprint_algorithm": "SHA-256 (uploaded file bytes)",
        "record_chain_algorithm": "HMAC-SHA256 sequential link chain",
        "tx_reference_algorithm": "SHA-256 canonical payload digest (internal reference only, not external tx)",
        "audit_chain_separation": (
            "Separate tables/chains (blockchain_records vs audit_logs); V1 shared AUDIT_HMAC_KEY "
            "derivation preserved for historical record compatibility"
        ),
        "notes": notes,
    }
