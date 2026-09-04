from typing import List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.database.session import get_db
from app.models.user import User
from app.models.blockchain import BlockchainRecord
from app.schemas.blockchain import BlockchainRecordResponse, IntegrityVerifyRequest, IntegrityVerifyResponse
from app.api.deps import get_current_user
from app.services.blockchain.ledger_service import ledger_service
from app.services.security.file_validator import calculate_sha256
from app.core.config import settings

router = APIRouter(prefix="/blockchain", tags=["Blockchain & Integrity Ledger"])


@router.get("/records", response_model=List[BlockchainRecordResponse])
async def list_ledger_records(
    limit: int = 50,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(BlockchainRecord).order_by(desc(BlockchainRecord.timestamp)).offset(offset).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/verify-hash", response_model=IntegrityVerifyResponse)
async def verify_hash(
    request: IntegrityVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await ledger_service.verify_hash_integrity(db, request.sha256_hash)
    return IntegrityVerifyResponse(
        sha256_hash=request.sha256_hash,
        status=res["status"],
        record=res["record"],
        message=res["message"]
    )


@router.post("/verify-file", response_model=IntegrityVerifyResponse)
async def verify_uploaded_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    sha256_hash = calculate_sha256(content)
    res = await ledger_service.verify_hash_integrity(db, sha256_hash)
    return IntegrityVerifyResponse(
        sha256_hash=sha256_hash,
        status=res["status"],
        record=res["record"],
        message=res["message"]
    )


@router.get("/status")
async def get_blockchain_status(current_user: User = Depends(get_current_user)):
    rpc_configured = bool(settings.BLOCKCHAIN_RPC_URL)
    return {
        "status": "ONLINE",
        "ledger_type": "ETHEREUM_COMPATIBLE_RPC" if rpc_configured else "SENTINEL_IMMUTABLE_CRYPTOGRAPHIC_LEDGER",
        "rpc_configured": rpc_configured,
        "rpc_endpoint": settings.BLOCKCHAIN_RPC_URL if rpc_configured else "LOCAL_EMBEDDED",
        "contract_address": settings.BLOCKCHAIN_CONTRACT_ADDRESS,
        "cryptographic_algorithm": "SHA-256 with Merkle-chained block proofs",
        "notes": "External EVM RPC not configured. Operating in high-assurance internal cryptographic ledger mode." if not rpc_configured else "Connected to external blockchain RPC network."
    }
