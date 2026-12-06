import json
import os
from typing import Any, Dict, List, Optional

import numpy as np

from app.config import settings
from app.services.supabase_store import SupabaseRest


def _json_default(obj):
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return str(obj)


class ExperimentStore:
    """Persistent storage for guest experiment history in Supabase."""

    _is_initialized: bool = False

    @classmethod
    def initialize(cls):
        cls._is_initialized = True

    @staticmethod
    def _db() -> SupabaseRest:
        return SupabaseRest()

    @classmethod
    def _persist_local_fallback(cls):
        # no-op: storage moved to Supabase
        return None

    @classmethod
    def save_experiment(
        cls,
        guest_user_id: str,
        experiment: Dict[str, Any],
        evaluation: Dict[str, Any],
        recommendations: Optional[List[Dict[str, Any]]] = None,
    ):
        db = cls._db()
        exp_row = {
            'id': str(experiment['id']),
            'guest_user_id': guest_user_id,
            'timestamp': experiment.get('timestamp'),
            'k': experiment.get('k'),
            'random_seed': experiment.get('randomSeed'),
            'preprocessing_version': experiment.get('preprocessingVersion'),
            'status': experiment.get('status', 'succeeded'),
            'dataset_file': experiment.get('datasetFile'),
            'primary_metric': json.loads(json.dumps(experiment.get('primaryMetric'), default=_json_default)),
            'message': experiment.get('message'),
            'started_at': experiment.get('startedAt'),
            'completed_at': experiment.get('completedAt'),
            'evaluation_available': experiment.get('evaluationAvailable', True),
        }
        db.upsert('experiments', exp_row, on_conflict='id')
        db.upsert('evaluations', {
            'experiment_id': str(experiment['id']),
            'guest_user_id': guest_user_id,
            'payload': json.loads(json.dumps(evaluation, default=_json_default)),
        }, on_conflict='experiment_id')
        if recommendations is not None:
            db.upsert('recommendations', {
                'experiment_id': str(experiment['id']),
                'guest_user_id': guest_user_id,
                'payload': json.loads(json.dumps(recommendations, default=_json_default)),
            }, on_conflict='experiment_id')

    @classmethod
    def list_experiments(cls, guest_user_id: str) -> List[Dict[str, Any]]:
        db = cls._db()
        rows = db.select('experiments', {
            'select': 'id,timestamp,k,random_seed,preprocessing_version,status,dataset_file,primary_metric,message,started_at,completed_at,evaluation_available',
            'guest_user_id': f'eq.{guest_user_id}',
            'order': 'timestamp.desc',
        })
        result = []
        for row in rows:
            result.append({
                'id': row['id'],
                'timestamp': row.get('timestamp'),
                'k': row.get('k'),
                'randomSeed': row.get('random_seed'),
                'preprocessingVersion': row.get('preprocessing_version'),
                'status': row.get('status'),
                'datasetFile': row.get('dataset_file'),
                'primaryMetric': row.get('primary_metric'),
                'message': row.get('message'),
                'startedAt': row.get('started_at'),
                'completedAt': row.get('completed_at'),
                'evaluationAvailable': row.get('evaluation_available'),
            })
        return result

    @classmethod
    def get_experiment(cls, guest_user_id: str, exp_id: str) -> Optional[Dict[str, Any]]:
        items = [x for x in cls.list_experiments(guest_user_id) if str(x.get('id')) == str(exp_id)]
        return items[0] if items else None

    @classmethod
    def get_evaluation(cls, guest_user_id: str, exp_id: str) -> Optional[Dict[str, Any]]:
        db = cls._db()
        rows = db.select('evaluations', {
            'select': 'payload',
            'guest_user_id': f'eq.{guest_user_id}',
            'experiment_id': f'eq.{exp_id}',
            'limit': '1',
        })
        if not rows:
            return None
        return rows[0].get('payload')

    @classmethod
    def get_recommendations(cls, guest_user_id: str, exp_id: str) -> Optional[List[Dict[str, Any]]]:
        db = cls._db()
        rows = db.select('recommendations', {
            'select': 'payload',
            'guest_user_id': f'eq.{guest_user_id}',
            'experiment_id': f'eq.{exp_id}',
            'limit': '1',
        })
        if not rows:
            return None
        payload = rows[0].get('payload')
        return payload if isinstance(payload, list) else None

    @classmethod
    def get_latest_experiment_id(cls, guest_user_id: str) -> Optional[str]:
        exps = cls.list_experiments(guest_user_id)
        if exps:
            return exps[0]['id']
        return None
