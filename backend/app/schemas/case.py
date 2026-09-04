from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, ConfigDict


class DocumentResponse(BaseModel):
    document_id: str
    case_id: str
    original_filename: str
    mime_type: str
    file_size: int
    sha256_hash: str
    doc_type: str
    processing_status: str
    upload_timestamp: datetime
    derived_path: Optional[str] = None
    ocr_result: Optional[Any] = None
    forensic_result: Optional[Any] = None

    model_config = ConfigDict(from_attributes=True)


class CaseCreate(BaseModel):
    title: Optional[str] = None
    notes: Optional[str] = None


class CaseResponse(BaseModel):
    case_id: str
    title: Optional[str] = None
    created_by: str
    status: str
    final_risk_level: str
    trust_score: Optional[float] = None
    summary_notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    documents: List[DocumentResponse] = []
    analysis: Optional[Any] = None

    model_config = ConfigDict(from_attributes=True)


class CaseUpdate(BaseModel):
    title: Optional[str] = None
    summary_notes: Optional[str] = None
