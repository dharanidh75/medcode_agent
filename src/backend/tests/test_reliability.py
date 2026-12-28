"""Synthetic requests, in-memory provider and PostgREST transports."""

from dataclasses import replace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import httpx
import test_m1

from app.config import Settings
from app.errors import ServiceError
from app.reliability import request
from app.services import CodingService


class RetryPolicy(IsolatedAsyncioTestCase):
    async def test_bounded(self):
        for statuses, expected in [
            ([503, 502, 200], 200),
            ([429] * 3, 429),
            ([400], 400),
            ([401], 401),
        ]:
            client = AsyncMock()
            client.request.side_effect = [httpx.Response(n) for n in statuses]
            response = await request(
                client, Settings(retry_delay=0), "GET", "https://fixture.invalid"
            )
            self.assertEqual(response.status_code, expected)
            self.assertEqual(client.request.await_count, len(statuses))

    async def test_long_retry_after(self):
        client = AsyncMock()
        client.request.return_value = httpx.Response(429, headers={"Retry-After": "60"})
        response = await request(client, Settings(), "POST", "https://fixture.invalid")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(client.request.await_count, 1)

    async def test_deadline_records_failure(self):
        repo, provider = AsyncMock(), AsyncMock()
        with patch("app.services.settings", Settings(job_timeout=0)):
            await CodingService(repo, provider).process(
                "one", "sample", attempt="current"
            )
        self.assertEqual(repo.update.await_args.kwargs["status"], "failed")
        self.assertEqual(repo.update.await_args.args, ("one", "processing", "current"))

    async def test_lost_claim(self):
        repo, provider = AsyncMock(), AsyncMock()
        repo.update.side_effect = ServiceError(409, "Conflict")
        await CodingService(repo, provider).process("one", "sample", attempt="old")
        provider.extract.assert_not_awaited()
        self.assertEqual(repo.update.await_count, 1)


class Recovery(TestCase):
    def setUp(self):
        test_m1.Workflow.setUp(self)
        self.coding.providers.config = replace(self.config, retry_delay=0)
        self.searches = 0

    def respond(self, req):
        if req.url.path == "/search":
            self.searches += 1
        if req.url.path == "/rest/v1/requests" and req.method in ("GET", "PATCH"):
            params = req.url.params
            self.assertEqual(params["owner_id"], "eq.fixture")
            if req.method == "PATCH" and (
                params["status"] != "eq." + self.row["status"]
                or params["structured_text->>attempt"]
                != "eq." + self.row["structured_text"].get("attempt", "")
            ):
                return httpx.Response(200, json=[])
        return test_m1.Workflow.respond(self, req)

    def test_recover_upload(self):
        self.fail = True
        self.api.post("/upload", files={"file": ("mock.txt", b"sample text")})
        self.assertEqual(self.row["status"], "failed")
        self.assertEqual(self.searches, 3)
        self.fail = False
        url = "/requests/one/retry"
        self.assertEqual(self.api.post(url).status_code, 200)
        self.assertEqual(self.row["status"], "done")
        self.assertEqual(self.row["results"][0]["sources"][0]["page"], 1)
        self.assertEqual(self.api.post(url).status_code, 409)
        self.assertEqual(self.searches, 4)
        queue = self.api.get("/queue")
        self.assertEqual(queue.json()[0]["count"], 1)
        self.assertNotIn("sample text", queue.text)
        self.assertNotIn("structured_text", queue.text)

    def test_stale_worker_cannot_finish(self):
        import asyncio

        self.row = {"status": "processing", "structured_text": {"attempt": "current"}}
        with self.assertRaises(ServiceError) as conflict:
            asyncio.run(
                self.coding.repo.update("one", "processing", "old", status="done")
            )
        self.assertEqual(conflict.exception.status, 409)
        self.assertEqual(self.row["status"], "processing")

    def test_expired_attempt(self):
        self.row = {
            "status": "processing",
            "raw_input": "sample text",
            "structured_text": {"attempt": "old", "started": 1},
        }
        self.assertEqual(self.api.post("/requests/one/retry").status_code, 200)
        self.assertEqual(self.row["status"], "done")

    def test_no_fabricated_page(self):
        self.row = {
            "status": "failed",
            "filename": "lost.pdf",
            "raw_input": "sample text",
        }
        self.assertEqual(self.api.post("/requests/one/retry").status_code, 409)
        self.assertEqual(self.searches, 0)

    def test_foreign(self):
        self.assertEqual(self.api.post("/requests/foreign/retry").status_code, 404)
