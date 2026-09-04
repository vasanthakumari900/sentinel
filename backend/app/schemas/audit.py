from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict


class AuditLogCreate(BaseModel):
    user_id: Optional[str] = None
    user_name: Optional[str] = None
    user_role: Optional[str] = None
    action: str
    resource: Optional[str] = None
    status: str = "SUCCESS"
    ip_address: Optional[str] = None
    details: Optional[str] = None


class AuditLogResponse(AuditLogCreate):
    id: str
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)
