"""Synthetic clinical text, no real users or provider requests."""

import json
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from pydantic import ValidationError
import httpx
from app.config import Settings
from app.extraction import mask, validate
from app.providers import Providers
from app.services import CodingService
from app.schemas import Extraction, Finding


def finding(term, span=None):
    return dict(term=term, source_span=span or term)


def fixture(**values):
    return Extraction.model_validate(
        {
            **dict(
                diagnoses=[],
                procedures=[],
                symptoms=[],
                medications=[],
                negated_findings=[],
            ),
            **values,
        }
    )


class Evidence(TestCase):
    def test_context(self):
        cases = [
            ("Patient denies cough.", "negated_findings"),
            ("No fever or cough.", "negated_findings"),
            ("cough ruled out.", "negated_findings"),
            ("Possible cough.", "uncertain_findings"),
            ("cough cannot be excluded.", "uncertain_findings"),
            ("Past medical history:\ncough", "historical_findings"),
            ("cough resolved.", "historical_findings"),
            ("Family history:\ncough", "family_history"),
            ("Mother reports her own cough.", "family_history"),
            ("Plan:\nAssess cough", "planned_findings"),
            ("No cough. Now cough.", "uncertain_findings"),
        ]
        for text, expected in cases:
            with self.subTest(note=text):
                active, _, held = validate(text, fixture(symptoms=[finding("cough")]))
                self.assertFalse(active)
                self.assertEqual(held[0]["reason"], expected)

    def test_section_reset_and_deduplication(self):
        row = finding("cough")
        active, groups, _ = validate(
            "Family history:\nnone\nAssessment:\ncough", fixture(symptoms=[row, row])
        )
        self.assertEqual(len(active), 1)
        self.assertEqual(groups["symptoms"], [row])

    def test_contrast(self):
        span = "No fever but cough present."
        active, _, held = validate(
            span, fixture(symptoms=[finding("fever", span), finding("cough", span)])
        )
        self.assertEqual([m.finding.term for m in active], ["cough"])
        self.assertEqual(held[0]["term"], "fever")

    def test_wrapped_denial(self):
        self.assertFalse(
            validate("No evidence of\ncough", fixture(symptoms=[finding("cough")]))[0]
        )

    def test_conflict(self):
        row = finding("sample")
        active, _, held = validate("sample", fixture(symptoms=[row], diagnoses=[row]))
        self.assertFalse(active)
        self.assertEqual(len(held), 1)

    def test_invalid_span(self):
        for row in [finding("invented"), finding("ache"), finding("ache", "headache")]:
            with self.assertRaises(ValueError):
                validate("headache", fixture(symptoms=[row]))
        with self.assertRaises(ValidationError):
            Finding(**finding("sample"), code="fake")

    def test_mask_preserves_offsets(self):
        note = "Name: Synthetic Person\nMRN: TEST-123\nsample@example.invalid\ncough"
        masked = mask(note)
        self.assertEqual(note.index("cough"), masked.index("cough"))
        for token in ["Synthetic", "TEST-123", "sample@"]:
            self.assertNotIn(token, masked)


class Pipeline(IsolatedAsyncioTestCase):
    async def test_routing_and_audit(self):
        repo, provider = AsyncMock(), AsyncMock()
        provider.extract.return_value = fixture(
            diagnoses=[finding("alpha")],
            procedures=[finding("beta")],
            symptoms=[finding("gamma")],
            medications=[finding("delta")],
        )
        await CodingService(repo, provider).process(
            "id",
            "MRN: TEST-123\nNo alpha. Planned beta. Possible gamma. Stopped delta.",
        )
        provider.search.assert_not_awaited()
        self.assertNotIn("TEST-123", provider.extract.await_args.args[0])
        saved = repo.update.await_args.kwargs
        self.assertEqual(saved["status"], "done")
        self.assertEqual(len(saved["structured_text"]["withheld"]), 4)
        self.assertEqual(saved["results"], [])

    async def test_partial_provider_failure(self):
        calls = []

        def respond(request):
            calls.append(request)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "length" if len(calls) > 1 else "stop",
                            "message": {"content": fixture().model_dump_json()},
                        }
                    ]
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            provider = Providers(
                http, Settings(extraction_chars=18, groq_key="fixture")
            )
            repo = AsyncMock()
            await CodingService(repo, provider).process(
                "id", "First sentence. Second sentence."
            )
            self.assertEqual(len(calls), 2)
            self.assertEqual(repo.update.await_args.kwargs["status"], "failed")
            self.assertTrue(
                all(
                    len(json.loads(r.content)["messages"][1]["content"]) <= 18
                    for r in calls
                )
            )
