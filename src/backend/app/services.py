import asyncio
import logging
import re
from dataclasses import asdict, dataclass
from time import time
from uuid import uuid4

from . import reporting
from .config import settings
from .documents import Document, Page
from .errors import ServiceError
from .extraction import LABELS, mask, validate
from .prompts import PROMPT_VERSION

log = logging.getLogger(__name__)


# Format checks only. A human must verify membership and relevance.
CODE_FORMATS = {
    "ICD-10-CM": r"[A-Z][0-9][A-Z0-9](?:[.]?[A-Z0-9]{1,4})?",
    "ICD-10-PCS": r"[0-9A-HJ-NP-Z]{7}",
    "RxNorm": r"[1-9][0-9]*",
}


def correction(row, item):
    if item.status != "corrected":
        return None
    code = (item.corrected_code or "").upper()
    pattern = CODE_FORMATS.get(row.get("code_system"), r"[A-Z0-9]+(?:[.-][A-Z0-9]+)*")
    if not code.isascii() or not re.fullmatch(pattern, code):
        raise ServiceError(
            422, "Check the correction format for the suggested code system"
        )
    if code.replace(".", "") == row["matched_code"].upper().replace(".", ""):
        raise ServiceError(
            422, "Approve the original suggestion or enter a different code"
        )
    return code


@dataclass
class JobProgress:
    stage: str = "processing"


def expired(status, started):
    return (
        status in ("pending", "processing")
        and isinstance(started, (int, float))
        and time() - started > settings.job_timeout + 60
    )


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

    @staticmethod
    def metadata(document):
        return {
            "attempt": uuid4().hex,
            "started": time(),
            "pages": [asdict(p) for p in document.pages] if document else [],
        }

    async def submit(self, text, filename=None, document=None):
        await self.providers.check()
        metadata = self.metadata(document)
        rid = await self.repo.create(text, filename, metadata)
        return rid, metadata["attempt"]

    async def retry(self, rid):
        row = await self.repo.get(rid)
        meta = row.get("structured_text") or {}
        status = row["status"]
        stale = expired(status, meta.get("started"))
        if (
            (status != "failed" and not stale)
            or row.get("review_version")
            or row.get("results")
        ):
            raise ServiceError(409, "Request is active or already reviewed")
        pages = meta.get("pages")
        if row.get("filename") and not pages:
            raise ServiceError(
                409, "Original page metadata missing. Upload the file again."
            )
        text = row["raw_input"]
        document = Document(text, tuple(Page(**p) for p in pages)) if pages else None
        await self.providers.check()
        metadata = self.metadata(document)
        await self.repo.update(
            rid,
            status,
            meta.get("attempt"),
            status="pending",
            structured_text=metadata,
            error_message=None,
        )
        return text, document, metadata["attempt"]

    async def process(self, rid, text, document=None, attempt=None):
        progress = JobProgress()
        try:
            await self.repo.update(rid, "pending", attempt, status="processing")
            progress.stage = "extraction"
            await asyncio.wait_for(
                self._code(rid, text, document, attempt, progress),
                timeout=settings.job_timeout,
            )
        except Exception as exc:  # noqa: BLE001 - contain worker failures without logging patient data
            log.error(
                "coding_failed stage=%s type=%s", progress.stage, type(exc).__name__
            )
            if progress.stage == "processing":
                return
            try:
                await self.repo.update(
                    rid,
                    "processing",
                    attempt,
                    status="failed",
                    error_message=f"Failed during {progress.stage}",
                )
            except Exception as error:  # noqa: BLE001 - allow stalled job recovery on storage failure
                log.error("failure_record_failed type=%s", type(error).__name__)

    async def _code(self, rid, text, document, attempt, progress):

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
        progress.stage = "retrieval"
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
        progress.stage = "storage"
        await self.repo.update(
            rid,
            "processing",
            attempt,
            status="done",
            structured_text=structured,
            results=results,
        )

    async def history(self, rid, before, limit):
        return await self.repo.history(rid, before, limit)

    async def review(self, rid, payload, review_version=None):
        current = await self.repo.get(rid)
        version = current["review_version"]
        if review_version is not None and review_version != version:
            raise ServiceError(409, "Review changed. Reload before saving")
        rows = [dict(row) for row in current.get("results") or []]
        if current["status"] != "done" or len(rows) != len(payload):
            raise ServiceError(409, "Reload the completed request")
        corrections = []
        for row, item in zip(rows, payload):
            if (
                item.concept != row["concept"]
                or item.matched_code != row["matched_code"]
            ):
                raise ServiceError(409, "Review does not match original suggestions")
            if (
                item.status in ("approved", "corrected")
                and not (row.get("source_span") or "").strip()
            ):
                raise ServiceError(422, "Missing source evidence. Flag this suggestion")
            if (row.get("status"), row.get("corrected_code")) == (
                item.status,
                item.corrected_code,
            ):
                continue
            code = correction(row, item)
            if row.get("status") == item.status and row.get("corrected_code") == code:
                continue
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

    async def dashboard(self, limit):
        return reporting.dashboard(await self.repo.dashboard_rows(limit))

    async def report(self, rid):
        return reporting.report(await self.repo.get(rid))

    async def queue(self):
        rows = await self.repo.queue()
        return [
            {
                "request_id": r["request_id"],
                "filename": r.get("filename"),
                "status": r["status"],
                "error_message": r.get("error_message"),
                "stalled": expired(r["status"], r.get("started")),
                "count": len(r.get("results") or []),
            }
            for r in rows
        ]
