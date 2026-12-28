"""Aggregate-only evaluation of retrieval. No patient text in reports."""

from collections import Counter
from math import ceil
from time import perf_counter_ns
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ranking import VERSION
from routing import domain_for
from schemas import SearchItem


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    category: Literal["diagnoses", "symptoms", "procedures", "medications"]
    system: Literal["ICD-10", "ICD-10-CM", "ICD-10-PCS", "RxNorm"]
    term: str = Field(min_length=1, max_length=256)
    expected: str | None = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def check_route(self):
        allowed = {
            "diagnoses": {"ICD-10", "ICD-10-CM"},
            "procedures": {"ICD-10-PCS"},
            "medications": {"RxNorm"},
        }
        if self.system not in allowed[domain_for(self.category)]:
            raise ValueError("Invalid benchmark route")
        return self

    def query(self):
        return SearchItem(category=self.category, term=self.term, concept=self.term)


def ratio(n, d):
    return round(n / d, 6) if d else None


def metrics(pairs):
    counts = Counter()
    for case, row in pairs:
        if (
            row.code_system != case.system
            or row.concept != case.term
            or row.ranking_version != VERSION
        ):
            raise ValueError("Unexpected vocabulary, order or version")
        abstain = row.matched_code is None
        codes = [] if abstain else [row.matched_code] + [c.code for c in row.candidates]
        if (
            abstain != (row.match_basis in {"ambiguous", "insufficient"})
            or (abstain and (row.candidates or row.confidence_score))
            or len(set(codes)) != len(codes)
            or any(not c.strip() for c in codes)
        ):
            raise ValueError("Inconsistent retrieval output")
        counts["total"] += 1
        counts["abstained"] += abstain
        if case.expected is None:
            counts["negative"] += 1
            counts["false_suggestions"] += not abstain
        else:
            counts["positive"] += 1
            counts["top1"] += case.expected == row.matched_code
            counts["top6"] += case.expected in codes[:6]
    n = counts["total"]
    if not n:
        raise ValueError("No cases")
    return {
        "total": n,
        "abstained": counts["abstained"],
        "top1_hits": counts["top1"],
        "top6_hits": counts["top6"],
        "false_suggestions": counts["false_suggestions"],
        "positives": counts["positive"],
        "negatives": counts["negative"],
        "top1_accuracy": ratio(counts["top1"], counts["positive"]),
        "recall_at_6": ratio(counts["top6"], counts["positive"]),
        "abstention_rate": ratio(counts["abstained"], n),
        "false_suggestion_rate": ratio(counts["false_suggestions"], counts["negative"]),
        "suggestion_precision": ratio(counts["top1"], n - counts["abstained"]),
    }


def evaluate(cases, search, repeats=10, batch_size=16):
    if not cases or not 1 <= batch_size <= 256 or not 1 <= repeats <= 1000:
        raise ValueError("Invalid run settings")
    batches = [
        [c.query() for c in cases[i : i + batch_size]]
        for i in range(0, len(cases), batch_size)
    ]
    baseline = []
    times = []
    for batch in batches:
        rows = search(batch)
        if len(rows) != len(batch):
            raise ValueError("Incomplete batch")
        baseline.extend(rows)
    pairs = list(zip(cases, baseline, strict=True))
    overall = metrics(pairs)
    for _ in range(repeats):
        offset = 0
        for batch in batches:
            start = perf_counter_ns()
            rows = search(batch)
            times.append(perf_counter_ns() - start)
            if rows != baseline[offset : offset + len(batch)]:
                raise ValueError("Unstable retrieval output")
            offset += len(batch)
    times.sort()
    return {
        "ranking_version": VERSION,
        "overall": overall,
        "by_system": {
            system: metrics((c, r) for c, r in pairs if c.system == system)
            for system in sorted({c.system for c in cases})
        },
        "performance": {
            "repeats": repeats,
            "batch_size_limit": batch_size,
            "batches": len(times),
            "p50_batch_ms": round(times[ceil(len(times) * 0.50) - 1] / 1e6, 4),
            "p95_batch_ms": round(times[ceil(len(times) * 0.95) - 1] / 1e6, 4),
            "queries_per_second": round(
                len(cases) * repeats * 1e9 / max(sum(times), 1), 2
            ),
        },
    }
