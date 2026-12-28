from dataclasses import asdict
import logging
from .errors import ServiceError
from .extraction import LABELS, mask, validate
from .prompts import PROMPT_VERSION

log = logging.getLogger(__name__)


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
            extracted = await self.providers.extract(mask(text))
            mentions, structured, held = validate(text, extracted, document)
            structured["extraction_version"] = PROMPT_VERSION
            structured["withheld"] = held
            queries = [
                {"category": m.category, "concept": m.query, "term": m.finding.term}
                for m in mentions
            ]
            if document:
                structured["pages"] = [asdict(page) for page in document.pages]
            stage = "retrieval"
            matches = await self.providers.search(queries) if queries else []
            results = []
            for mention, match in zip(mentions, matches, strict=True):
                if match.concept != mention.query:
                    raise ValueError("Mismatched search response")
                system = match.code_system or LABELS[mention.category]
                allowed = {LABELS[mention.category]}
                if mention.category in ("diagnoses", "symptoms"):
                    allowed.add("ICD-10")
                if system not in allowed:
                    raise ValueError("Unexpected vocabulary")
                if match.match_basis in ("ambiguous", "insufficient"):
                    if (
                        match.matched_code
                        or match.matched_description
                        or match.candidates
                        or match.confidence_score
                    ):
                        raise ValueError("Invalid abstention")
                    held.append(
                        {
                            **mention.finding.model_dump(),
                            "sources": mention.sources,
                            "reason": match.match_basis + "_retrieval",
                            "code_system": system,
                            "ranking_version": match.ranking_version,
                        }
                    )
                    continue
                if not match.matched_code or not match.matched_description:
                    raise ValueError("Missing suggestion")
                results.append(
                    {
                        **match.model_dump(),
                        **mention.finding.model_dump(exclude={"term"}),
                        "concept": mention.finding.term,
                        "sources": mention.sources,
                        "category": mention.category,
                        "code_system": system if match.code_system else None,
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
