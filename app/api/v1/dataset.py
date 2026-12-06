import hashlib
from typing import Optional
from fastapi import APIRouter, File, Header, HTTPException, Query, UploadFile
from pydantic import BaseModel
from app.services.data_loader import DatasetManager
from app.config import settings
from app.core.exceptions import DatasetNotReadyException
from app.core.i18n import get_message, resolve_language
from app.schemas.dataset import DataQualitySnapshot

router = APIRouter(prefix="/dataset", tags=["Dataset"])

class DatasetVerifyRequest(BaseModel):
    filename: str
    fileSize: Optional[int] = None

@router.get("/status")
def get_dataset_status(dataset: Optional[str] = Query(default=None)):
    """SRS FR-001: Check availability and status of the reference dataset."""
    DatasetManager.ensure_loaded()
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()

    if dataset:
        try:
            return DatasetManager.get_dataset_status(dataset)
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    clean = DatasetManager.get_clean_data()
    rfm = DatasetManager.get_rfm_data()
    date_range = DatasetManager.get_date_range()

    return {
        "filename": settings.DATA_PATH.name,
        "status": "ready",
        "cleanTransactionsCount": len(clean),
        "uniqueCustomersCount": len(rfm),
        "dateRange": date_range,
        "observationDate": DatasetManager.get_observation_date_str()
    }

@router.post("/verify")
def verify_dataset_file(payload: DatasetVerifyRequest):
    """
    Verify dataset file metadata selected in the frontend without re-uploading
    the entire file contents. If it matches the reference dataset, reuse in-memory data.
    """
    result = DatasetManager.verify_uploaded_dataset(payload.filename, payload.fileSize)
    if not result["matched"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result

@router.post("/upload")
async def upload_dataset_file(
    file: UploadFile = File(...),
    lang: Optional[str] = Query(None, description="Response language (id/en)"),
    accept_language: Optional[str] = Header(None, alias="Accept-Language"),
):
    """
    Verify uploaded file contents against the already-loaded reference dataset.
    Identical files reuse existing processed results without re-parsing.
    """
    filename = file.filename or ""
    resolved_lang = resolve_language(lang, accept_language)
    try:
        metadata = DatasetManager.verify_uploaded_dataset(filename)
        if not metadata["matched"]:
            raise HTTPException(status_code=400, detail=metadata["message"])

        expected_size = metadata.get("fileSize")
        uploaded_size = 0
        content_hash = hashlib.sha256()
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            uploaded_size += len(chunk)
            if expected_size is not None and uploaded_size > expected_size:
                raise HTTPException(status_code=413, detail=get_message("upload_too_large", resolved_lang))
            content_hash.update(chunk)

        result = DatasetManager.verify_uploaded_dataset(
            filename,
            uploaded_size,
            content_hash.hexdigest()
        )
        if not result["matched"]:
            raise HTTPException(status_code=400, detail=result["message"])
        return result
    finally:
        await file.close()

@router.get("/quality", response_model=DataQualitySnapshot, response_model_exclude_none=True)
def get_dataset_quality(dataset: Optional[str] = Query(default=None)):
    """
    SRS FR-002, FR-003, FR-004:
    Returns the data quality profile, cleaning summary, anomaly indicators,
    and comprehensive data rules.
    """
    DatasetManager.ensure_loaded()
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()

    try:
        return DatasetManager.get_quality_snapshot(dataset)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
