"""Read-only projections. Never include patient text in dashboard statistics."""

from collections import Counter
from typing import Literal
from pydantic import BaseModel, Field
from .errors import ServiceError
from .extraction import LABELS


class Entry(BaseModel):
    position: int
    system: str
    decision: Literal["approved", "corrected"]
    original: str = Field(min_length=1)
    code: str = Field(min_length=1)
    evidence: str = Field(min_length=1)
    pages: list[int]


class Report(BaseModel):
    request_id: str
    revision: int = Field(gt=0)
    withheld: int
    entries: list[Entry] = Field(min_length=1)


def dashboard(rows):
    counts = Counter()
    for row in rows:
        state = row["status"]
        if state == "done":
            state = (
                "reviewed"
                if row["review_complete"]
                else ("partial" if row["review_version"] else "unreviewed")
            )
        counts[state] += 1
    return {"total": len(rows), "counts": dict(counts)}


def report(row):
    results = row.get("results")
    if (
        row["status"] != "done"
        or not row["review_complete"]
        or not results
        or row["review_version"] < 1
    ):
        raise ServiceError(409, "Complete the review before generating a report")
    entries = []
    for position, item in enumerate(results, 1):
        status = item.get("status")
        span = item.get("source_span") or ""
        original = item.get("matched_code")
        code = item.get("corrected_code") if status == "corrected" else original
        system = item.get("code_system")
        expected = LABELS.get(item.get("category"))
        if (
            status not in ("approved", "corrected")
            or not original
            or not code
            or not span.strip()
            or span not in row["raw_input"]
            or not expected
            or (
                system
                and system != expected
                and not (system == "ICD-10" and expected == "ICD-10-CM")
            )
        ):
            raise ServiceError(
                409, "Check the saved decisions and evidence before reporting"
            )
        entries.append(
            Entry(
                position=position,
                system=system or "Unspecified (legacy)",
                decision=status,
                original=original,
                code=code,
                evidence=span,
                pages=[s["page"] for s in item.get("sources") or []],
            )
        )
    return Report(
        request_id=str(row["request_id"]),
        revision=row["review_version"],
        withheld=len((row.get("structured_text") or {}).get("withheld") or []),
        entries=entries,
    )
