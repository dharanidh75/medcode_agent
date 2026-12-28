from unittest import TestCase
from unittest.mock import patch

import main
from fastapi.testclient import TestClient


class ReleaseCheck(TestCase):
    def test_full_vocabulary_required(self):
        client = TestClient(main.app)
        indexes = {
            k: {"faiss": object(), "metadata": {"system": v}}
            for k, v in main.SYSTEMS.items()
        }
        with (
            patch.object(main, "model", object()),
            patch.object(main, "indexes", indexes),
        ):
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/ready").status_code, 503)
            indexes["diagnoses"]["metadata"]["system"] = "ICD-10-CM"
            self.assertEqual(client.get("/ready").json(), {"status": "ready"})
            indexes["medications"]["faiss"] = None
            self.assertEqual(client.get("/ready").status_code, 503)
            with patch.object(main, "model", None):
                self.assertEqual(client.get("/ready").status_code, 503)
