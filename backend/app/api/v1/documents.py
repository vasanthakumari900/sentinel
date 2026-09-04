import os
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database.session import get_db
from app.models.user import User
from app.models.case import ScreeningCase
from app.models.document import Document
from app.schemas.case import DocumentResponse
from app.api.deps import get_current_user
from app.services.security.file_validator import validate_uploaded_file
from app.services.storage.storage_service import storage_service
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/documents", tags=["Document Management"])


@router.post("/upload", response_model=DocumentResponse)
async def upload_document(
    case_id: str = Form(...),
    doc_type: str = Form("UNKNOWN"),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Verify case exists
    stmt = select(ScreeningCase).where(ScreeningCase.case_id == case_id)
    result = await db.execute(stmt)
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    # Validate file format and magic bytes
    content, mime_type, sha256_hash, file_size = await validate_uploaded_file(file)

    # Save to secure storage
    storage_path, safe_filename = storage_service.save_evidence(case_id, file.filename, content)

    # Create document record
    doc = Document(
        case_id=case_id,
        original_filename=file.filename,
        storage_path=storage_path,
        mime_type=mime_type,
        file_size=file_size,
        sha256_hash=sha256_hash,
        doc_type=doc_type.upper(),
        processing_status="UPLOADED"
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    await audit_service.log_event(
        db, action="UPLOAD_DOCUMENT", user_id=current_user.id,
        user_name=current_user.name, user_role=current_user.role,
        resource=doc.document_id, status="SUCCESS",
        details=f"Uploaded {file.filename} ({round(file_size/1024, 1)} KB, SHA-256: {sha256_hash[:12]}...)"
    )

    return doc


@router.get("/{document_id}/file")
async def get_document_file(
    document_id: str,
    derived: bool = False,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(Document).where(Document.document_id == document_id)
    result = await db.execute(stmt)
    doc = result.scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    target_path = doc.derived_path if (derived and doc.derived_path) else doc.storage_path
    if not os.path.exists(target_path):
        raise HTTPException(status_code=404, detail="Physical evidence file not found on disk.")

    media_type = "image/png" if derived else doc.mime_type
    return FileResponse(target_path, media_type=media_type, filename=doc.original_filename)
