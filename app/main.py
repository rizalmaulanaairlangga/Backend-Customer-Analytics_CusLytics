from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from app.config import settings
from app.services.data_loader import DatasetManager
from app.services.experiment_store import ExperimentStore
from app.api.v1.router import api_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    print(f"[{settings.PROJECT_NAME}] Starting application...")
    try:
        # 1. Load the configured cleaned transaction dataset and its derived data files
        DatasetManager.ensure_loaded()
        # 2. Initialize persistent experiment history store
        ExperimentStore.initialize()
    except Exception as e:
        print(f"[{settings.PROJECT_NAME}] Warning during startup: {e}")
        
    yield
    print(f"[{settings.PROJECT_NAME}] Shutting down CusLytics server...")

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.PROJECT_VERSION,
    description="Customer Analytics & Continuous ML Studio API (SRS CSIS Compliant)",
    lifespan=lifespan
)

allowed_origins = [o.strip() for o in settings.ALLOWED_ORIGINS.split(',') if o.strip()] if getattr(settings, 'ALLOWED_ORIGINS', '') else ['*']
allow_credentials = '*' not in allowed_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API V1 Router
app.include_router(api_router, prefix=settings.API_V1_STR)

@app.get("/")
def read_root():
    return RedirectResponse(url="/docs")

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "datasetReady": DatasetManager.is_ready()
    }
