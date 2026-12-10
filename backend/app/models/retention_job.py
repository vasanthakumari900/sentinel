from datetime import datetime
from sqlalchemy import Column, DateTime, Integer, String
from app.database.base import Base


class SchedulerLock(Base):
    """Cross-worker database lease preventing duplicate scheduled retention job execution."""

    __tablename__ = "scheduler_locks"

    job_name = Column(String(64), primary_key=True)
    owner_id = Column(String(64), nullable=True)
    locked_until = Column(DateTime(timezone=True), nullable=True, index=True)
    next_eligible_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_started_at = Column(DateTime(timezone=True), nullable=True)
    last_completed_at = Column(DateTime(timezone=True), nullable=True)
    last_run_status = Column(String(30), nullable=True)
    last_error = Column(String(400), nullable=True)
    consecutive_failures = Column(Integer, default=0, nullable=False)
    attempt_count = Column(Integer, default=0, nullable=False)
