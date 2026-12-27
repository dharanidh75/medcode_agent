from routing import domain_for, valid_hits
from schemas import Candidate, ConceptResult


class InvalidCategory(Exception):
    pass


class IndexUnavailable(Exception):
    pass


def compute_rrf(
    dense_results: list[int], sparse_results: list[int], k: int = 60
) -> dict[int, float]:
    rrf_scores = {}
    for rank, doc_id in enumerate(dense_results):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    for rank, doc_id in enumerate(sparse_results):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return rrf_scores


def retrieve(queries, model, indexes, normalize, argsort):
    results = []
    for item in queries:
        concept = item.concept
        domain = domain_for(item.category)
        if domain is None:
            raise InvalidCategory()
        domain_idx = indexes[domain]
        if domain_idx["faiss"] is None or not domain_idx["metadata"]:
            raise IndexUnavailable()

        faiss_index = domain_idx["faiss"]
        metadata = domain_idx["metadata"]
        codes = metadata["codes"]
        descriptions = metadata["descriptions"]
        bm25 = metadata["bm25"]

        # Dense search
        concept_emb = model.encode([concept], convert_to_numpy=True)
        normalize(concept_emb)
        _, ids = faiss_index.search(concept_emb, k=20)
        dense_results = valid_hits(ids[0].tolist(), len(codes))

        # Sparse search (BM25)
        tokenized_query = concept.lower().split(" ")
        bm25_scores = bm25.get_scores(tokenized_query)
        sparse_results = argsort(bm25_scores)[::-1][:20].tolist()

        # RRF
        rrf_scores = compute_rrf(dense_results, sparse_results)

        # Sort by RRF score
        ranked_indices = sorted(
            rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True
        )

        if not ranked_indices:
            raise IndexUnavailable()

        top_indices = ranked_indices[:6]
        candidates = []
        for doc_id in top_indices:
            raw_score = rrf_scores[doc_id]
            # Legacy API score is a scaled fusion rank, not a probability.
            rank_score = min(raw_score * 30, 1.0)
            candidates.append(
                Candidate(
                    code=codes[doc_id],
                    description=descriptions[doc_id],
                    score=round(rank_score, 4),
                )
            )

        top_match = candidates[0]
        results.append(
            ConceptResult(
                concept=concept,
                matched_code=top_match.code,
                matched_description=top_match.description,
                confidence_score=top_match.score,
                candidates=candidates[1:],
            )
        )

    return results
