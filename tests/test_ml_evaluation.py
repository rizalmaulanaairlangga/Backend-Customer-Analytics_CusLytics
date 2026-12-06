import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app


def _make_eval(exp_id: str, k: int):
    return {
        "experiment": {
            "id": exp_id,
            "timestamp": "2026-12-05T10:00:00+00:00",
            "k": k,
            "randomSeed": 42,
            "status": "succeeded",
            "preprocessingVersion": "1.0.0",
            "customersEvaluated": 10,
            "clusterCount": k,
            "datasetFile": "cleaned_transactions.csv",
        },
        "metrics": {
            "inertia": 100.0 / k,
            "silhouette": {"status": "valid", "value": 0.5, "reason": "ok"},
        },
        "clusters": [
            {
                "clusterId": idx,
                "customerCount": 5 if k == 2 else (4 if idx == 0 else 3),
                "percentage": 50.0 if k == 2 else 33.3,
                "profile": {"statistic": "mean", "recency": 10.0, "frequency": 2.0, "monetary": 100.0},
            }
            for idx in range(k)
        ],
        "points": [],
        "monetaryUnit": "GBP",
    }


class MlEvaluationLookupTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.evals = {
            "exp-old": _make_eval("exp-old", 2),
            "exp-latest": _make_eval("exp-latest", 3),
        }

    def test_evaluation_endpoints_return_requested_non_latest_experiment(self):
        with (
            patch("app.api.v1.ml.ExperimentStore.get_latest_experiment_id", return_value="exp-latest"),
            patch("app.api.v1.ml.ExperimentStore.get_evaluation", side_effect=lambda eid: self.evals.get(eid)),
        ):
            r_path = self.client.get("/api/v1/ml/evaluation/exp-old")
            self.assertEqual(r_path.status_code, 200)
            self.assertEqual(r_path.json()["experiment"]["id"], "exp-old")

            r_query = self.client.get("/api/v1/ml/evaluation", params={"experimentId": "exp-old"})
            self.assertEqual(r_query.status_code, 200)
            self.assertEqual(r_query.json()["experiment"]["id"], "exp-old")

            r_latest_override = self.client.get("/api/v1/ml/evaluation/latest", params={"experimentId": "exp-old"})
            self.assertEqual(r_latest_override.status_code, 200)
            self.assertEqual(r_latest_override.json()["experiment"]["id"], "exp-old")

            r_latest = self.client.get("/api/v1/ml/evaluation/latest")
            self.assertEqual(r_latest.status_code, 200)
            self.assertEqual(r_latest.json()["experiment"]["id"], "exp-latest")


if __name__ == "__main__":
    unittest.main()
