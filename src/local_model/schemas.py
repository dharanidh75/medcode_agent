from typing import Literal
from pydantic import BaseModel, Field


class SearchItem(BaseModel):
    concept: str = Field(min_length=1, max_length=2400)
    category: str
    term: str | None = Field(None, min_length=1, max_length=256)


class SearchRequest(BaseModel):
    queries: list[SearchItem] = Field(max_length=256)


class Candidate(BaseModel):
    code: str
    description: str
    score: float = Field(ge=0, le=1)


class ConceptResult(BaseModel):
    concept: str
    matched_code: str | None
    matched_description: str | None
    confidence_score: float = Field(ge=0, le=1)
    candidates: list[Candidate]
    code_system: str
    match_basis: Literal["exact", "hybrid", "ambiguous", "insufficient"]
    ranking_version: str
