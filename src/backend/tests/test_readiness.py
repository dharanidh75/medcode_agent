import asyncio
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import httpx
from app.config import Settings
from app.providers import Providers
from app.readiness import Readiness
from app.repository import RequestRepository
from fastapi.testclient import TestClient
from main import app


class Probe(IsolatedAsyncioTestCase):
    async def test_concurrent_and_expiry(self):
        config = Settings(
            database="https://db.invalid",
            key="fixture",
            model_url="https://model.invalid",
            groq_key="fixture",
        )
        calls = []

        def handle(request):
            calls.append(request)
            self.assertEqual(request.method, "GET")
            if request.url.host == "model.invalid":
                self.assertNotIn("apikey", request.headers)
                return httpx.Response(200, json={"status": "ready"})
            self.assertEqual(request.url.params["limit"], "0")
            self.assertEqual(request.url.params["owner_id"], "eq.fixture")
            return httpx.Response(200, json=[])

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            probe = Readiness(
                RequestRepository(client, config, "fixture"),
                Providers(client, config),
                config,
            )
            self.assertEqual(
                await asyncio.gather(*(probe.check() for _ in range(8))), [True] * 8
            )
            self.assertEqual(len(calls), 3)
            probe.until = 0
            probe.storage.schema_ready = AsyncMock(
                side_effect=httpx.ReadTimeout("secret")
            )
            self.assertFalse(await probe.check())
            probe.until = 0
            probe.storage.schema_ready = AsyncMock(return_value=True)
            probe.providers.model_ready = AsyncMock(return_value=False)
            self.assertFalse(await probe.check())

    async def test_missing_configuration(self):
        probe = Readiness(AsyncMock(), AsyncMock(), Settings(groq_key=""))
        self.assertFalse(await probe.check())
        probe.storage.schema_ready.assert_not_awaited()


class Endpoint(TestCase):
    def test_liveness_and_readiness(self):
        client = TestClient(app)
        probe = AsyncMock()
        with patch.object(app.state, "readiness", probe, create=True):
            probe.check.return_value = False
            self.assertEqual(client.get("/health").status_code, 200)
            result = client.get("/ready")
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.json(), {"detail": "Service unavailable"})
            self.assertIn("no-store", result.headers["cache-control"])
            probe.check.return_value = True
            self.assertEqual(client.get("/ready").status_code, 200)
