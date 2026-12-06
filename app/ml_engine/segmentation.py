import datetime
import uuid
from typing import Dict, Any, List, Optional
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

from app.services.experiment_store import ExperimentStore
from app.ml_engine.rules import generate_action_recommendations
from app.config import settings

def execute_kmeans_pipeline(
    rfm_df: pd.DataFrame,
    k: int = 4,
    random_seed: int = 42,
    date_range: Optional[Dict[str, str]] = None,
    guest_user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    SRS FR-010, FR-011, FR-012, FR-013:
    Complete K-Means Segmentation Pipeline:
    1. Log1p transformation & StandardScaler (FR-010)
    2. K-Means clustering model with deterministic random seed (FR-011)
    3. Metric evaluation: Inertia & Silhouette score (FR-013)
    4. Cluster profile computation (Recency, Frequency, Monetary)
    5. Persistent experiment metadata & evaluation storage (FR-012)
    6. Rule-based Action Center recommendation generation (FR-015)
    """
    features = rfm_df[['Recency', 'Frequency', 'Monetary']].copy()
    features_log = np.log1p(features)
    
    scaler = StandardScaler()
    scaled_data = scaler.fit_transform(features_log)
    
    kmeans = KMeans(n_clusters=k, random_state=random_seed, n_init=10)
    labels = kmeans.fit_predict(scaled_data)
    
    inertia = float(kmeans.inertia_)
    
    # Compute silhouette score
    try:
        if len(rfm_df) > 3000:
            sil_score = float(silhouette_score(scaled_data, labels, sample_size=2000, random_state=random_seed))
        else:
            sil_score = float(silhouette_score(scaled_data, labels))
        sil_metric = {
            "status": "valid",
            "value": round(sil_score, 3),
            "reason": f"Computed using a representative data sample (seed {random_seed})."
        }
    except Exception as e:
        sil_score = None
        sil_metric = {
            "status": "unavailable",
            "value": None,
            "reason": f"Silhouette computation not possible: {str(e)}"
        }
        
    df_clustered = rfm_df.copy()
    df_clustered['Cluster'] = labels
    total_customers = len(df_clustered)
    
    # Compute per-cluster profiles
    clusters_eval = []
    clusters_ml_studio = []
    
    for c_id in range(k):
        c_data = df_clustered[df_clustered['Cluster'] == c_id]
        count = len(c_data)
        pct = round((count / total_customers) * 100, 2)
        
        r_mean = round(float(c_data['Recency'].mean()), 1)
        f_mean = round(float(c_data['Frequency'].mean()), 1)
        m_mean = round(float(c_data['Monetary'].mean()), 2)
        
        clusters_eval.append({
            "clusterId": c_id,
            "customerCount": count,
            "percentage": pct,
            "profile": {
                "statistic": "mean",
                "recency": r_mean,
                "frequency": f_mean,
                "monetary": m_mean
            }
        })
        
        # Descriptive naming for ML Studio
        clusters_ml_studio.append({
            "clusterId": c_id,
            "name": f"Cluster {c_id + 1} (Size: {pct}%)",
            "customerCount": count,
            "percentage": pct,
            "recencyMean": r_mean,
            "frequencyMean": f_mean,
            "monetaryMean": m_mean
        })
        
    # Sample points for scatter visualization (max 600 points to keep payload lightweight)
    sample_points_df = df_clustered.sample(n=min(600, total_customers), random_state=random_seed)
    points_eval = []
    for _, row in sample_points_df.iterrows():
        points_eval.append({
            "customerId": str(row['CustomerID']),
            "clusterId": int(row['Cluster']),
            "recency": round(float(row['Recency']), 1),
            "frequency": round(float(row['Frequency']), 1),
            "monetary": round(float(row['Monetary']), 2)
        })
        
    exp_id = f"exp_{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:4]}"
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    
    experiment_obj = {
        "id": exp_id,
        "timestamp": now_iso,
        "k": k,
        "randomSeed": random_seed,
        "preprocessingVersion": "1.0.0 (Log1p + StandardScaler)",
        "status": "succeeded",
        "datasetFile": settings.DATA_PATH.name,
        "primaryMetric": {
            "label": "Inertia",
            "value": round(inertia, 2)
        },
        "message": f"K-Means with K={k} successfully trained on {total_customers} customers.",
        "startedAt": now_iso,
        "completedAt": now_iso,
        "evaluationAvailable": True
    }
    
    evaluation_obj = {
        "experiment": {
            "id": exp_id,
            "timestamp": now_iso,
            "k": k,
            "randomSeed": random_seed,
            "status": "succeeded",
            "preprocessingVersion": "1.0.0",
            "customersEvaluated": total_customers,
            "clusterCount": k,
            "datasetFile": settings.DATA_PATH.name
        },
        "metrics": {
            "inertia": round(inertia, 2),
            "silhouette": sil_metric
        },
        "clusters": clusters_eval,
        "points": points_eval,
        "monetaryUnit": "GBP"
    }
    
    # Generate rule-based Action Center recommendations (FR-015)
    recommendations = generate_action_recommendations(
        df_clustered=df_clustered,
        experiment_id=exp_id,
        date_range=date_range
    )
    
    # Save to persistent store (NFR-04, NFR-06, FR-015)
    if guest_user_id:
        ExperimentStore.save_experiment(guest_user_id, experiment_obj, evaluation_obj, recommendations)
    
    return {
        "experiment": experiment_obj,
        "evaluation": evaluation_obj,
        "train_response": {
            "experimentId": exp_id,
            "k": k,
            "inertia": round(inertia, 2),
            "silhouetteScore": round(sil_score, 3) if sil_score is not None else None,
            "clusters": clusters_ml_studio,
            "recommendations": [
                {
                    "clusterId": int(rec.get("evidence", {}).get("cluster", {}).get("clusterId", 0)),
                    "category": rec["category"],
                    "title": rec["title"],
                    "finding": rec["finding"],
                    "suggestedAction": rec["suggestedAction"],
                    "limitations": rec["limitations"][0] if rec.get("limitations") else ""
                }
                for rec in recommendations[:k]
            ]
        },
        "recommendations": recommendations
    }
