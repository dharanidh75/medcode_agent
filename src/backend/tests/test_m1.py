"""Synthetic records only. All network calls terminate at MockTransport."""

import ast
import json
from pathlib import Path
from unittest import TestCase
import httpx
from fastapi.testclient import TestClient
from main import app
from app.config import Settings
from app.controllers import service
from app.providers import Providers
from app.repository import RequestRepository
from app.services import CodingService


class Workflow(TestCase):
    def setUp(self):
        self.extracted = dict(
            diagnoses=[dict(term="sample", source_span="sample text")],
            procedures=[],
            symptoms=[],
            medications=[],
            negated_findings=[],
        )
        self.row = {}
        self.corrections = []
        self.fail = False
        self.http = httpx.AsyncClient(transport=httpx.MockTransport(self.respond))
        self.config = Settings(
            database="https://db.invalid",
            key="fixture",
            model_url="https://model.invalid",
            groq_key="fixture",
        )
        self.coding = CodingService(
            RequestRepository(self.http, self.config, "fixture"),
            Providers(self.http, self.config),
        )
        app.dependency_overrides[service] = lambda: self.coding
        self.addCleanup(app.dependency_overrides.clear)
        self.api = TestClient(app)
        import asyncio

        self.addCleanup(lambda: asyncio.run(self.http.aclose()))

    def respond(self, request):
        path = request.url.path
        body = json.loads(request.content) if request.content else {}
        if path == "/health":
            result = {"status": "ok"}
        elif path.endswith("/completions"):
            result = {"choices": [{"message": {"content": json.dumps(self.extracted)}}]}
        elif path == "/search":
            if self.fail:
                raise httpx.ReadTimeout("private text")
            result = [
                dict(
                    concept=q["concept"],
                    matched_code="TEST",
                    matched_description="example",
                    confidence_score=0.5,
                    candidates=[],
                )
                for q in body["queries"]
            ]
        elif path == "/rest/v1/requests":
            if request.method == "POST":
                self.row = dict(body, request_id="one", review_version=0)
            if request.method == "PATCH":
                self.row.update(body)
            result = [self.row] if self.row else []
        elif path == "/rest/v1/rpc/medcode_review":
            self.corrections.extend(body["p_changes"])
            self.row.update(results=body["p_results"], review_version=1)
            result = len(body["p_changes"])
        else:
            raise AssertionError(path)
        return httpx.Response(200, json=result)

    def submit(self):
        reply = self.api.post("/process", json={"raw_text": "sample text"})
        self.assertEqual(reply.json(), {"status": "pending", "request_id": "one"})

    def test_upload_review(self):
        self.assertIn("no-store", self.api.get("/requests").headers["cache-control"])
        self.assertEqual(self.api.get("/health").status_code, 200)
        reply = self.api.post("/upload", files={"file": ("sample.txt", b"sample text")})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(self.api.get("/requests").json()[0]["status"], "done")
        row = self.api.get("/requests/one").json()["results"][0]
        self.assertEqual(row["status"], "unreviewed")
        row.update(status="corrected", corrected_code="NEW", source_span="tampered")
        saved = self.api.post("/requests/one/corrections", json=[row])
        self.assertEqual(saved.json()["inserted"], 1)
        self.assertEqual(self.corrections[0]["original_text_span"], "sample text")
        self.assertEqual(
            self.api.get("/corrections/reviewed-ids").json()["reviewed_ids"], ["one"]
        )

    def test_missing_key(self):
        self.coding.providers.config = Settings(groq_key="")
        self.assertEqual(
            self.api.post("/process", json={"raw_text": "sample"}).status_code, 503
        )
        self.assertFalse(self.row)

    def test_search_timeout(self):
        self.fail = True
        self.submit()
        self.assertEqual(self.row["status"], "failed")
        self.assertNotIn("private", self.row["error_message"])

    def test_no_findings(self):
        self.extracted["negated_findings"] = self.extracted.pop("diagnoses")
        self.extracted["diagnoses"] = []
        self.fail = True
        self.submit()
        self.assertEqual(self.row["status"], "done")
        self.assertEqual(self.row["results"], [])

    def test_bad_extraction(self):
        for data in (
            {"diagnoses": []},
            dict(
                self.extracted,
                diagnoses=[dict(term="invented", source_span="invented")],
            ),
        ):
            self.extracted = data
            self.submit()
            self.assertEqual(self.row["status"], "failed")

    def test_mismatched_review(self):
        self.submit()
        response = self.api.post(
            "/requests/one/corrections",
            json=[dict(concept="sample", matched_code="fake", status="flagged")],
        )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(self.corrections)

    def test_invalid_input(self):
        self.assertEqual(self.api.get("/requests/absent").status_code, 404)
        self.assertEqual(
            self.api.post("/upload", files={"file": ("a.exe", b"text")}).status_code,
            415,
        )
        self.assertEqual(
            self.api.post("/process", json={"raw_text": " "}).status_code, 422
        )


class Architecture(TestCase):
    def test_import_boundaries(self):
        for name, blocked in {
            "controllers": {"repository", "providers", "httpx"},
            "services": {"httpx", "fastapi", "controllers"},
            "repository": {"fastapi", "controllers", "services"},
        }.items():
            source = (
                Path(__file__).resolve().parents[1] / "app" / (name + ".py")
            ).read_text()
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn(node.module, blocked)
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name, blocked)
