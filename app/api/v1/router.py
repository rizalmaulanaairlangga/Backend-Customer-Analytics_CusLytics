from fastapi import APIRouter, Depends
from app.api.v1.dataset import router as dataset_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.ml import router as ml_router
from app.api.v1.action_center import router as action_center_router
from app.api.v1.reports import router as reports_router
from app.api.v1.status import router as status_router
from app.api.v1.auth import router as auth_router
from app.api.v1.internal import router as internal_router
from app.core.guest import require_guest
from app.core.exceptions import DatasetNotReadyException
from app.services.data_loader import DatasetManager


def ensure_dataset_ready() -> None:
    DatasetManager.ensure_loaded()
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()


api_router = APIRouter()

api_router.include_router(status_router)
api_router.include_router(auth_router)
api_router.include_router(internal_router)
api_router.include_router(dataset_router, dependencies=[Depends(require_guest)])
api_router.include_router(analytics_router, dependencies=[Depends(require_guest), Depends(ensure_dataset_ready)])
api_router.include_router(ml_router, dependencies=[Depends(require_guest), Depends(ensure_dataset_ready)])
api_router.include_router(action_center_router, dependencies=[Depends(require_guest), Depends(ensure_dataset_ready)])
api_router.include_router(reports_router, dependencies=[Depends(require_guest), Depends(ensure_dataset_ready)])
