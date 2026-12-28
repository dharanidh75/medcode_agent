from typing import Literal, Annotated
from pydantic import BaseModel, Field, StringConstraints, ConfigDict
from .config import settings

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Code = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
Score = Annotated[float, Field(ge=0, le=1)]


class SubmitRequest(BaseModel):
    raw_text: Text = Field(max_length=settings.max_chars)


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    term: Text = Field(max_length=256)
    source_span: Text = Field(max_length=2000)


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diagnoses: list[Finding]
    procedures: list[Finding]
    symptoms: list[Finding]
    medications: list[Finding]
    negated_findings: list[Finding]
    uncertain_findings: list[Finding] = Field(default_factory=list)
    historical_findings: list[Finding] = Field(default_factory=list)
    family_history: list[Finding] = Field(default_factory=list)
    planned_findings: list[Finding] = Field(default_factory=list)


class Candidate(BaseModel):
    code: Code
    description: Text
    score: Score


class Match(BaseModel):
    concept: Text
    matched_code: Code | None
    matched_description: Text | None
    match_basis: Literal["exact", "hybrid", "ambiguous", "insufficient", "legacy"] = (
        "legacy"
    )
    code_system: Literal["ICD-10", "ICD-10-CM", "ICD-10-PCS", "RxNorm"] | None = None
    ranking_version: Text = "legacy"
    confidence_score: Score
    candidates: list[Candidate]


class Review(BaseModel):
    concept: Text
    matched_code: Code
    status: Literal["flagged", "corrected", "unreviewed", "approved"]
    corrected_code: Code | None = None
