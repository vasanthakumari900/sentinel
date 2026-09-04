import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.database.session import init_db
from app.api.v1.auth import router as auth_router
from app.api.v1.cases import router as cases_router
from app.api.v1.documents import router as documents_router
from app.api.v1.screening import router as screening_router
from app.api.v1.blockchain import router as blockchain_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.reports import router as reports_router
from app.api.v1.audit import router as audit_router
from app.api.v1.users import router as users_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize DB and storage directories on startup
    await init_db()
    yield


app = FastAPI(
    title="SENTINEL ID — Forensic Intelligence API",
    description="AI-Based Fake Identity & Document Screening System | Ministry of Home Affairs | SIH26188",
    version=settings.VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount derived storage for forensic heatmap inspection
os.makedirs(settings.DERIVED_DIR, exist_ok=True)
app.mount("/static/derived", StaticFiles(directory=settings.DERIVED_DIR), name="derived_static")

# Include Routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(cases_router, prefix=settings.API_V1_STR)
app.include_router(documents_router, prefix=settings.API_V1_STR)
app.include_router(screening_router, prefix=settings.API_V1_STR)
app.include_router(blockchain_router, prefix=settings.API_V1_STR)
app.include_router(analytics_router, prefix=settings.API_V1_STR)
app.include_router(reports_router, prefix=settings.API_V1_STR)
app.include_router(audit_router, prefix=settings.API_V1_STR)
app.include_router(users_router, prefix=settings.API_V1_STR)


@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "HEALTHY",
        "service": "SENTINEL ID Engine",
        "version": settings.VERSION,
        "security_domain": "Blockchain & Cybersecurity",
        "organization": "Ministry of Home Affairs",
        "problem_statement": "SIH26188"
    }
