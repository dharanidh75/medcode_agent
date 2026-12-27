from unittest import TestCase
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from app.config import Settings
from main import app

OWNER = "11111111-1111-4111-8111-111111111111"


class Access(TestCase):
    def setUp(self):
        self.calls = []
        self.client = TestClient(app)
        self.http = httpx.AsyncClient(transport=httpx.MockTransport(self.handle))
        import asyncio

        self.addCleanup(lambda: asyncio.run(self.http.aclose()))
        from app.repository import RequestRepository
        from app.services import CodingService

        cfg = Settings(database="https://test.invalid", key="fixture")
        for key, value in dict(
            config=cfg,
            http=self.http,
            build_service=lambda owner: CodingService(
                RequestRepository(self.http, cfg, owner), None
            ),
        ).items():
            self.enterContext(patch.object(app.state, key, value, create=True))

    def handle(self, r):
        if r.url.path == "/auth/v1/user":
            token = r.headers["authorization"]
            if token == "Bearer invalid":
                return httpx.Response(401)
            return httpx.Response(
                200,
                json={
                    "id": OWNER,
                    "role": "authenticated",
                    "is_anonymous": token == "Bearer guest",
                },
            )
        self.calls.append(r)
        return httpx.Response(200, json=[])

    def test_routes_require_identity(self):
        for method, path in [
            ("GET", "/requests"),
            ("GET", "/requests/foreign"),
            ("GET", "/corrections/reviewed-ids"),
            ("POST", "/requests/foreign/corrections"),
            ("POST", "/process"),
            ("POST", "/upload"),
        ]:
            self.assertEqual(self.client.request(method, path).status_code, 401)
        self.assertFalse(self.calls)

    def test_reject_invalid(self):
        for token, code in [("invalid", 401), ("guest", 403)]:
            self.assertEqual(
                self.client.get(
                    "/requests", headers={"Authorization": "Bearer " + token}
                ).status_code,
                code,
            )
        self.assertFalse(self.calls)

    def test_scoped_read_and_review(self):
        self.client.headers["Authorization"] = "Bearer test"
        self.assertEqual(self.client.get("/requests?owner_id=other").status_code, 200)
        self.assertEqual(self.client.get("/corrections/reviewed-ids").status_code, 200)
        self.assertEqual(self.client.get("/requests/foreign").status_code, 404)
        self.assertEqual(
            self.client.post("/requests/foreign/corrections", json=[]).status_code, 404
        )
        self.assertEqual(len(self.calls), 4)
        for call in self.calls:
            self.assertEqual(call.method, "GET")
            self.assertEqual(call.url.params["owner_id"], "eq." + OWNER)
            self.assertNotIn("authorization", call.headers)
