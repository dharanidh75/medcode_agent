from pydantic import BaseModel


class SearchItem(BaseModel):
    concept: str
    category: str


class SearchRequest(BaseModel):
    queries: list[SearchItem]


class Candidate(BaseModel):
    code: str
    description: str
    score: float


class ConceptResult(BaseModel):
    concept: str
    matched_code: str
    matched_description: str
    confidence_score: float
    candidates: list[Candidate]
