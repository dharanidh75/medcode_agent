from collections import defaultdict
from math import isfinite
from routing import domain_for
from ranking import DEPTH, VERSION, SYSTEMS, rank
from schemas import ConceptResult


class InvalidCategory(Exception):
    pass


class IndexUnavailable(Exception):
    pass


def retrieve(queries, model, indexes, normalize):
    batches = defaultdict(dict)
    keys = []
    for item in queries:
        domain = domain_for(item.category)
        if domain is None:
            raise InvalidCategory()
        entry = indexes.get(domain)
        if not entry or entry["faiss"] is None or not entry["metadata"]:
            raise IndexUnavailable()
        term = (item.term or item.concept).strip()
        if not term:
            raise InvalidCategory()
        batches[domain][term] = None
        keys.append((domain, term))
    output = {}
    for domain, terms in batches.items():
        meta = indexes[domain]["metadata"]
        index = indexes[domain]["faiss"]
        vectors = model.encode(list(terms), convert_to_numpy=True)
        normalize(vectors)
        scores, ids = index.search(vectors, k=min(DEPTH, len(meta["codes"])))
        for term, row, values in zip(terms, ids, scores, strict=True):
            dense = {}
            for idx, score in zip(row, values, strict=True):
                if idx == -1:
                    continue
                if not 0 <= idx < len(meta["codes"]) or not isfinite(score):
                    raise IndexUnavailable()
                dense[int(idx)] = float(score)
            ranked, basis = rank(term, meta, dense)
            best = ranked[0] if ranked else None
            output[domain, term] = dict(
                matched_code=best.code if best else None,
                matched_description=best.description if best else None,
                confidence_score=best.score if best else 0,
                candidates=ranked[1:],
                match_basis=basis,
                ranking_version=VERSION,
                code_system=meta.get("system", SYSTEMS[domain]),
            )
    return [
        ConceptResult(concept=item.concept, **output[key])
        for item, key in zip(queries, keys, strict=True)
    ]
