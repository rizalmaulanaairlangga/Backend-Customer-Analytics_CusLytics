from typing import Optional
from fastapi import APIRouter, Depends, Header, Query, Path, Request
from app.services.data_loader import DatasetManager
from app.services.experiment_store import ExperimentStore
from app.core.exceptions import DatasetNotReadyException, ExperimentNotFoundException, InvalidExperimentConfigException
from app.core.i18n import get_message, resolve_language
from app.core.security import verify_admin_access
from app.core.guest import require_guest
from app.schemas.ml_studio import TrainRequest, TrainResponse, MLStudioWorkspace, MLStudioExperiment
from app.schemas.model_evaluation import ModelEvaluationSnapshot
from app.ml_engine.segmentation import execute_kmeans_pipeline
from app.ml_engine.clustering import evaluate_elbow_curve
from app.ml_engine.decision_tree import evaluate_decision_tree_feasibility

router = APIRouter(prefix="/ml", tags=["Machine Learning"])

@router.get("/workspace", response_model=MLStudioWorkspace)
def get_ml_workspace(
    request: Request,
    guest_user_id: str = Depends(require_guest),
    lang: Optional[str] = Query(None, description="Response language (id/en)"),
    accept_language: Optional[str] = Header(None, alias="Accept-Language"),
):
    """
    SRS FR-011, FR-012:
    Provides the ML Studio workspace containing RFM feature statistics,
    preprocessing status, and the history of all saved experiments.
    """
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()

    resolved_lang = resolve_language(lang, accept_language)
    features_stat = DatasetManager.get_rfm_feature_stats()
    experiments = ExperimentStore.list_experiments(guest_user_id)
    
    return {
        "rfm": {
            "status": "available",
            "message": get_message("rfm_ready", resolved_lang),
            "features": features_stat
        },
        "preprocessing": {
            "status": "available",
            "name": "Log1p + StandardScaler",
            "version": "1.0.0"
        },
        "history": experiments
    }

@router.post("/train", response_model=TrainResponse)
def train_model(payload: TrainRequest, guest_user_id: str = Depends(require_guest), _: bool = Depends(verify_admin_access)):
    """
    SRS FR-011, FR-012, FR-013:
    Triggers K-Means model training and returns TrainResponse.
    """
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()
        
    if payload.k < 2 or payload.k > 8:
        raise InvalidExperimentConfigException()
        
    rfm = DatasetManager.get_rfm_data()
    date_range = DatasetManager.get_date_range()
    
    result = execute_kmeans_pipeline(
        rfm_df=rfm,
        k=payload.k,
        random_seed=payload.randomSeed,
        date_range=date_range,
        guest_user_id=guest_user_id,
    )
    return result["train_response"]

@router.post("/run", response_model=MLStudioExperiment)
def run_experiment(payload: TrainRequest, guest_user_id: str = Depends(require_guest), _: bool = Depends(verify_admin_access)):
    """
    Modeling endpoint that returns an MLStudioExperiment object
    (compatible with the frontend ML Studio Service).
    """
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()
        
    if payload.k < 2 or payload.k > 8:
        raise InvalidExperimentConfigException()
        
    rfm = DatasetManager.get_rfm_data()
    date_range = DatasetManager.get_date_range()
    
    result = execute_kmeans_pipeline(
        rfm_df=rfm,
        k=payload.k,
        random_seed=payload.randomSeed,
        date_range=date_range,
        guest_user_id=guest_user_id,
    )
    return result["experiment"]

@router.get("/experiments")
def list_experiments(guest_user_id: str = Depends(require_guest)):
    """SRS FR-014: History of all executed experiments."""
    return ExperimentStore.list_experiments(guest_user_id)

@router.get("/evaluation/{experiment_id}", response_model=ModelEvaluationSnapshot)
def get_model_evaluation(
    experiment_id: str = Path(..., description="Experiment ID (or 'latest')"),
    experimentId: Optional[str] = Query(None, description="Optional Experiment ID override when path is 'latest'"),
    guest_user_id: str = Depends(require_guest),
):
    """
    SRS FR-013, FR-014:
    Returns comprehensive model evaluation (Inertia, Silhouette, cluster profiles, and coordinate points).
    If experiment_id == 'latest', returns the evaluation of the most recent experiment unless experimentId query param is provided.
    """
    if experiment_id.lower() == "latest" and experimentId and experimentId.strip().lower() != "latest":
        experiment_id = experimentId.strip()

    if experiment_id.lower() == "latest":
        latest_id = ExperimentStore.get_latest_experiment_id(guest_user_id)
        if not latest_id:
            # If no experiment exists yet, automatically train a baseline K=4 experiment
            if not DatasetManager.is_ready():
                raise DatasetNotReadyException()
            res = execute_kmeans_pipeline(
                DatasetManager.get_rfm_data(),
                k=4,
                random_seed=42,
                date_range=DatasetManager.get_date_range(),
                guest_user_id=guest_user_id,
            )
            return res["evaluation"]
        experiment_id = latest_id
        
    eval_data = ExperimentStore.get_evaluation(guest_user_id, experiment_id)
    if not eval_data:
        raise ExperimentNotFoundException(experiment_id)
    return eval_data

@router.get("/evaluation", response_model=ModelEvaluationSnapshot)
def get_model_evaluation_by_query(
    experimentId: Optional[str] = Query(None, description="Experiment ID"),
    guest_user_id: str = Depends(require_guest),
):
    """Fallback model evaluation endpoint when queried via query parameter."""
    target_id = experimentId or "latest"
    return get_model_evaluation(target_id, guest_user_id=guest_user_id)

@router.get("/elbow-curve")
def get_elbow_curve(
    minK: int = Query(2, ge=2, le=7),
    maxK: int = Query(8, ge=3, le=8),
    randomSeed: int = Query(42),
    guest_user_id: str = Depends(require_guest),
):
    """Elbow Curve analysis to assist in selecting an optimal K value."""
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()
    rfm = DatasetManager.get_rfm_data()
    return evaluate_elbow_curve(rfm, min_k=minK, max_k=maxK, random_seed=randomSeed)

@router.get("/decision-tree-feasibility")
def check_decision_tree_feasibility(guest_user_id: str = Depends(require_guest)):
    """
    SRS Section 6.3 & FR-019 & AC-12:
    Decision Tree Model Feasibility Gate for Repeat Purchase Prediction.
    Verifies temporal split, majority class baseline, and generalization metrics.
    """
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()
    cust_df = DatasetManager.get_customer_clean_data()
    return evaluate_decision_tree_feasibility(cust_df)
