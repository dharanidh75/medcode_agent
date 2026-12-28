from dataclasses import asdict
import logging
from .errors import ServiceError

log = logging.getLogger(__name__)


def evidence_queries(text, extraction):
    queries = []
    evidence = []
    for category in ("diagnoses", "procedures", "symptoms", "medications"):
        for finding in getattr(extraction, category):
            if (
                finding.source_span not in text
                or finding.term not in finding.source_span
            ):
                raise ValueError("Unsupported extraction")
            query = f"{finding.source_span} (Concept: {finding.term})"
            queries.append({"concept": query, "category": category})
            evidence.append(finding)
    return queries, evidence


class CodingService:
    def __init__(self, repository, providers):
        self.repo = repository
        self.providers = providers

    async def recent(self, status, limit):
        return await self.repo.recent(status, limit)

    async def get(self, rid):
        return await self.repo.get(rid)

    async def reviewed_ids(self):
        return await self.repo.reviewed_ids()

    async def submit(self, text, filename=None):
        await self.providers.check()
        return await self.repo.create(text, filename)

    async def process(self, rid, text, document=None):
        stage = "processing"
        try:
            await self.repo.update(rid, status=stage)
            stage = "extraction"
            extracted = await self.providers.extract(text)
            queries, evidence = evidence_queries(text, extracted)
            sources = [
                document.sources(f.source_span)
                if document
                else [{"page": 1, "method": "text"}]
                for f in evidence
            ]
            if any(not matches for matches in sources):
                raise ValueError("Evidence crosses a page boundary")
            structured = extracted.model_dump()
            if document:
                structured["pages"] = [asdict(page) for page in document.pages]
            stage = "retrieval"
            matches = await self.providers.search(queries) if queries else []
            results = []
            for query, finding, match, refs in zip(
                queries, evidence, matches, sources, strict=True
            ):
                if match.concept != query["concept"]:
                    raise ValueError("Mismatched search response")
                results.append(
                    {
                        **match.model_dump(),
                        "concept": finding.term,
                        "source_span": finding.source_span,
                        "sources": refs,
                        "category": query["category"],
                        "status": "unreviewed",
                        "corrected_code": None,
                    }
                )
            stage = "storage"
            await self.repo.update(
                rid,
                status="done",
                structured_text=structured,
                results=results,
            )
        except Exception as exc:
            log.error("coding_failed stage=%s type=%s", stage, type(exc).__name__)
            try:
                await self.repo.update(
                    rid, status="failed", error_message=f"Failed during {stage}"
                )
            except Exception as error:
                log.error("failure_record_failed type=%s", type(error).__name__)

    async def review(self, rid, payload, review_version=None):
        current = await self.repo.get(rid)
        version = current["review_version"]
        if review_version is not None and review_version != version:
            raise ServiceError(409, "Review changed. Reload before saving")
        rows = current.get("results") or []
        if current["status"] != "done" or len(rows) != len(payload):
            raise ServiceError(409, "Reload the completed request")
        corrections = []
        for row, item in zip(rows, payload):
            if (
                item.concept != row["concept"]
                or item.matched_code != row["matched_code"]
            ):
                raise ServiceError(409, "Review does not match original suggestions")
            code = item.corrected_code if item.status == "corrected" else None
            if item.status == "corrected" and not code:
                raise ServiceError(422, "Enter a correction")
            row.update(status=item.status, corrected_code=code)
            if item.status in ("flagged", "corrected"):
                corrections.append(
                    {
                        "request_id": rid,
                        "original_text_span": row.get("source_span") or row["concept"],
                        "model_code": row["matched_code"],
                        "coder_corrected_code": code,
                    }
                )
        count = await self.repo.save(rid, rows, corrections, version)
        return {"status": "success", "inserted": count}
