import unittest
from unittest.mock import patch

from app.api.v1.router import ensure_dataset_ready
from app.core.exceptions import DatasetNotReadyException
from app.services.data_loader import DatasetManager


class EnsureDatasetReadyTests(unittest.TestCase):
    def test_raises_503_when_dataset_still_not_ready(self):
        with patch.object(
            DatasetManager, "ensure_loaded", classmethod(lambda cls: None)
        ), patch.object(
            DatasetManager, "is_ready", classmethod(lambda cls: False)
        ):
            with self.assertRaises(DatasetNotReadyException) as caught:
                ensure_dataset_ready()

        self.assertEqual(caught.exception.status_code, 503)

    def test_triggers_load_when_cold_then_passes(self):
        state = {"ready": False, "ensure_calls": 0}

        def fake_ensure(cls):
            state["ensure_calls"] += 1
            state["ready"] = True

        with patch.object(
            DatasetManager, "ensure_loaded", classmethod(fake_ensure)
        ), patch.object(
            DatasetManager, "is_ready", classmethod(lambda cls: state["ready"])
        ):
            ensure_dataset_ready()

        self.assertEqual(state["ensure_calls"], 1)


if __name__ == "__main__":
    unittest.main()
