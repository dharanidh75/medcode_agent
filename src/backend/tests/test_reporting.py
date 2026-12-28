from unittest import TestCase
import httpx
import test_m1
from app.reporting import dashboard, report
from app.errors import ServiceError


def sample():
    return dict(
        request_id="one",
        review_version=2,
        review_complete=True,
        status="done",
        raw_input="synthetic sample unrelated",
        structured_text={"withheld": [{}]},
        results=[
            dict(
                category="diagnoses",
                code_system="ICD-10-CM",
                status="corrected",
                matched_code="A00",
                corrected_code="A01",
                source_span="sample",
                sources=[{"page": 1}],
            )
        ],
    )


class Projections(TestCase):
    def test_breakdown(self):
        rows = [
            dict(status=s, review_version=v, review_complete=c)
            for s, v, c in [
                ("failed", 0, False),
                ("done", 0, False),
                ("done", 2, False),
                ("done", 3, True),
            ]
        ]
        self.assertEqual(
            dashboard(rows),
            dict(total=4, counts=dict(failed=1, partial=1, unreviewed=1, reviewed=1)),
        )
        self.assertEqual(dashboard([])["total"], 0)

    def test_inconsistent_snapshot(self):
        for changes in [
            dict(status="flagged"),
            dict(corrected_code=None),
            dict(source_span="invented"),
            dict(code_system="RxNorm"),
        ]:
            row = sample()
            row["results"][0].update(changes)
            with self.assertRaises(ServiceError):
                report(row)

    def test_approved_ignores_stale_edit(self):
        row = sample()
        row["results"][0]["status"] = "approved"
        self.assertEqual(report(row).entries[0].code, "A00")


class ReportingAPI(TestCase):
    setUp = test_m1.Workflow.setUp

    def respond(self, request):
        params = request.url.params
        self.assertEqual(params["owner_id"], "eq.fixture")
        if "limit" in params:
            self.assertEqual(params["select"], "status,review_complete,review_version")
            return httpx.Response(200, json=[dict(status="failed")])
        return httpx.Response(200, json=[self.row] if self.row else [])

    def test_dashboard(self):
        self.assertEqual(self.api.get("/dashboard").json()["counts"], {"failed": 1})
        self.assertEqual(self.api.get("/dashboard?limit=501").status_code, 422)

    def test_access_and_minimization(self):
        url = "/requests/one/report"
        self.assertEqual(self.api.get(url).status_code, 404)
        self.row = sample()
        self.row["review_complete"] = False
        self.assertEqual(self.api.get(url).status_code, 409)
        self.row["review_complete"] = True
        response = self.api.get(url)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertNotIn("unrelated", response.text)
        self.assertEqual(response.json()["entries"][0]["code"], "A01")
        self.assertEqual(response.json()["withheld"], 1)
