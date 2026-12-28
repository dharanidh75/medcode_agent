"""Rank evidence, never a calibrated clinical probability."""

from collections import defaultdict
import re
import numpy as np
from schemas import Candidate

MODEL_NAME = "abhinand/MedEmbed-large-v0.1"
SYSTEMS = {"diagnoses": "ICD-10", "procedures": "ICD-10-PCS", "medications": "RxNorm"}
DEPTH = 20
MAX_CODES = 6
MIN_SUPPORT = 0.45
VERSION = "m5.1"


def tokens(text):
    return re.findall(r"[a-z0-9]+(?:\.\d+)?|[+%/-]", text.casefold())


def exact_map(descriptions):
    lookup = defaultdict(list)
    for i, description in enumerate(descriptions):
        lookup[" ".join(tokens(description))].append(i)
    return dict(lookup)


def positive_hits(scores):
    scores = np.asarray(scores)
    valid = np.flatnonzero(np.isfinite(scores) & (scores > 0))
    if len(valid) > DEPTH:
        cutoff = np.partition(scores[valid], -DEPTH)[-DEPTH]
        higher = valid[scores[valid] > cutoff]
        valid = np.concatenate(
            (higher, valid[scores[valid] == cutoff][: DEPTH - len(higher)])
        )
    return sorted(valid.tolist(), key=lambda i: (-scores[i], i))


def qualifiers(words):
    return {
        w
        for w in words
        if any(c.isdigit() for c in w)
        or w
        in {
            "right",
            "left",
            "bilateral",
            "acute",
            "chronic",
            "mg",
            "mcg",
            "ml",
            "g",
            "%",
            "oral",
            "intravenous",
        }
    }


def rank(term, metadata, dense):
    words = tokens(term)
    if not words:
        return [], "insufficient"
    required = set(words)
    specific = qualifiers(required)
    descriptions = metadata["descriptions"]
    codes = metadata["codes"]
    exact = metadata["exact"].get(" ".join(words), [])
    exact_codes = {codes[i] for i in exact}
    if len(exact_codes) > 1:
        return [], "ambiguous"
    sparse = positive_hits(metadata["bm25"].get_scores(words))
    lexical = {idx: 1 / (1 + rank / 5) for rank, idx in enumerate(sparse)}
    candidates = []
    for idx in set(dense).union(lexical, exact):
        code = codes[idx]
        description = descriptions[idx]
        if not code or not description:
            continue
        target = set(tokens(description))
        if qualifiers(target) != specific:
            continue
        coverage = len(required & target) / len(required)
        similarity = min(1, max(0, dense.get(idx, 0)))
        # Sparse rank can reinforce token coverage but never supply evidence alone.
        score = 0.45 * similarity + 0.40 * coverage + 0.15 * lexical.get(idx, 0)
        if idx in exact:
            score = 1.0
        elif coverage < 0.5 or score < MIN_SUPPORT:
            continue
        else:
            score = min(score, 0.999)
        candidates.append(
            Candidate(code=code, description=description, score=round(score, 4))
        )
    candidates.sort(key=lambda c: (-c.score, c.code, c.description))
    unique = {}
    for candidate in candidates:
        unique.setdefault(candidate.code, candidate)
        if len(unique) == MAX_CODES:
            break
    ranked = list(unique.values())
    if not ranked:
        return [], "insufficient"
    if not exact and len(ranked) > 1 and ranked[0].score == ranked[1].score:
        return [], "ambiguous"
    return ranked, "exact" if exact else "hybrid"
