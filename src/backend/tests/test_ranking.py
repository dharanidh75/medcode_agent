from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from app.schemas import Extraction, Match
from app.services import CodingService


class RankingBoundary(IsolatedAsyncioTestCase):
    async def run_match(self, **changes):
        repo = AsyncMock()
        provider = AsyncMock()
        provider.extract.return_value = Extraction(
            diagnoses=[],
            procedures=[],
            symptoms=[],
            negated_findings=[],
            medications=[dict(term="sample", source_span="sample")],
        )
        values = dict(
            concept="sample (Concept: sample)",
            matched_code="TEST",
            matched_description="sample",
            confidence_score=1,
            candidates=[],
            match_basis="exact",
            code_system="RxNorm",
            ranking_version="m5.1",
        )
        provider.search.return_value = [Match(**{**values, **changes})]
        await CodingService(repo, provider).process("fixture", "sample")
        return repo.update.await_args.kwargs

    async def test_wrong_system_fails(self):
        result = await self.run_match(code_system="ICD-10-PCS")
        self.assertEqual(result["status"], "failed")

    async def test_withheld(self):
        result = await self.run_match(
            match_basis="ambiguous",
            matched_code=None,
            matched_description=None,
            confidence_score=0,
        )
        self.assertEqual(result["results"], [])
        held = result["structured_text"]["withheld"][0]
        self.assertEqual(held["reason"], "ambiguous_retrieval")
        self.assertEqual(held["source_span"], "sample")

    async def test_preserves_provenance(self):
        result = await self.run_match()
        row = result["results"][0]
        self.assertEqual(row["status"], "unreviewed")
        self.assertEqual(row["code_system"], "RxNorm")
        self.assertEqual(row["ranking_version"], "m5.1")
