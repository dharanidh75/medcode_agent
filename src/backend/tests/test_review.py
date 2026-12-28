import httpx
import test_m1
from unittest import TestCase
from app.services import correction, ServiceError
from app.schemas import Review


class Formats(TestCase):
    def test_routes(self):
        for system, valid, invalid in [
            ("ICD-10-CM", "A00.1", "123"),
            ("RxNorm", "123", "A00"),
            ("ICD-10-PCS", "0000000", "123"),
        ]:
            row = dict(code_system=system, matched_code="TEST")
            item = Review(
                concept="sample",
                matched_code="TEST",
                status="corrected",
                corrected_code=valid,
            )
            self.assertEqual(correction(row, item), valid)
            item.corrected_code = invalid
            with self.assertRaises(ServiceError):
                correction(row, item)


class Reviews(TestCase):
    setUp = test_m1.Workflow.setUp
    submit = test_m1.Workflow.submit

    def respond(self, request):
        if request.url.path.endswith("/medcode_reviews"):
            self.assertEqual(
                dict(request.url.params),
                dict(
                    owner_id="eq.fixture",
                    request_id="eq.one",
                    review_version="lt.4",
                    limit="2",
                    order="review_version.desc",
                    select="review_version,recorded_at,decisions",
                ),
            )
            return httpx.Response(200, json=[])
        return test_m1.Workflow.respond(self, request)

    def test_history(self):
        self.assertEqual(
            self.api.get("/requests/one/reviews?before=4&limit=2").json(), []
        )
        self.assertEqual(
            self.api.get("/requests/one/reviews?limit=51").status_code, 422
        )

    def test_partial_review(self):
        self.submit()
        row = self.row["results"][0]
        self.row["results"].append(dict(row, concept="second"))
        first = dict(row, status="corrected", corrected_code="NEW")
        second = dict(self.row["results"][1], status="flagged")
        url = "/requests/one/corrections"
        self.assertEqual(self.api.post(url, json=[first, second]).json()["inserted"], 2)
        second["status"] = "approved"
        self.assertEqual(
            self.api.post(
                url, json=[first, second], headers={"X-Review-Version": "0"}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.api.post(
                url, json=[first, second], headers={"X-Review-Version": "1"}
            ).json()["inserted"],
            0,
        )
        self.assertEqual(len(self.corrections), 2)
        self.assertEqual(self.row["results"][1]["status"], "approved")

    def test_invalid_decisions(self):
        self.submit()
        row = self.row["results"][0]
        for code in ["TEST", "free text", None]:
            self.assertEqual(
                self.api.post(
                    "/requests/one/corrections",
                    json=[dict(row, status="corrected", corrected_code=code)],
                ).status_code,
                422,
            )
        row["source_span"] = ""
        self.assertEqual(
            self.api.post(
                "/requests/one/corrections",
                json=[dict(row, status="approved", source_span="invented")],
            ).status_code,
            422,
        )
        self.assertEqual(self.row["review_version"], 0)
