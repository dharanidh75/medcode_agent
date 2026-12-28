"""Offline M9 benchmark. Only use synthetic or de-identified, reviewed labels."""

import argparse
import json
import sys
from pathlib import Path

import faiss
import numpy as np
from rank_bm25 import BM25Okapi

from evaluation import Case, evaluate
from ranking import MODEL_NAME, exact_map, tokens
from retrieval import retrieve
from routing import domain_for


class TokenEncoder:
    """Deterministic bag-of-words vectors for pipeline regression only."""

    def __init__(self, names):
        self.words = sorted({word for name in names for word in tokens(name)})

    def encode(self, terms, *, convert_to_numpy=True):
        vectors = np.zeros((len(terms), len(self.words)), dtype="float32")
        for i, term in enumerate(terms):
            words = set(tokens(term))
            vectors[i] = [w in words for w in self.words]
        return vectors


def synthetic():
    catalogs = {
        "diagnoses": (
            "ICD-10-CM",
            ["alpha pattern", "left delta", "echo", "echo", "sigma sign"],
        ),
        "procedures": (
            "ICD-10-PCS",
            ["beta repair", "right gamma", "tau procedure", "tau procedure"],
        ),
        "medications": ("RxNorm", ["zeta oral", "theta 5 mg", "kappa", "kappa"]),
    }
    model = TokenEncoder([n for _, names in catalogs.values() for n in names])
    indexes = {}
    for domain, (system, names) in catalogs.items():
        vectors = model.encode(names)
        faiss.normalize_L2(vectors)
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        indexes[domain] = {
            "faiss": index,
            "metadata": {
                "system": system,
                "codes": [domain[0] + str(i) for i in range(len(names))],
                "descriptions": names,
                "exact": exact_map(names),
                "bm25": BM25Okapi([tokens(n) for n in names]),
            },
        }
    labels = [
        ("diagnoses", "alpha pattern", "d0"),
        ("diagnoses", "pattern alpha", "d0"),
        ("symptoms", "sigma sign", "d4"),
        ("diagnoses", "right delta", None),
        ("diagnoses", "echo", None),
        ("symptoms", "unknown", None),
        ("procedures", "beta repair", "p0"),
        ("procedures", "repair beta", "p0"),
        ("procedures", "left gamma", None),
        ("procedures", "tau procedure", None),
        ("procedures", "alpha pattern", None),
        ("procedures", "right gamma", "p1"),
        ("medications", "zeta oral", "m0"),
        ("medications", "theta 5 mg", "m1"),
        ("medications", "5 mg theta", "m1"),
        ("medications", "theta 10 mg", None),
        ("medications", "kappa", None),
        ("medications", "beta repair", None),
    ]
    cases = [
        Case(category=c, term=t, expected=e, system=catalogs[domain_for(c)][0])
        for c, t, e in labels
    ]
    return cases, model, indexes


def reviewed(path):
    with path.open(encoding="utf-8") as source:
        cases = [Case.model_validate_json(line) for line in source if line.strip()]
    if not cases or len({(c.category, c.term.casefold()) for c in cases}) != len(cases):
        raise ValueError("Missing or duplicate labels")
    from sentence_transformers import SentenceTransformer

    import main

    for domain in {domain_for(c.category) for c in cases}:
        if not main.load_index(domain):
            raise ValueError("Index missing")
    return cases, SentenceTransformer(MODEL_NAME, local_files_only=True), main.indexes


def run(args):
    cases, model, indexes = reviewed(args.labels) if args.labels else synthetic()

    def search(batch):
        return retrieve(batch, model, indexes, faiss.normalize_L2)

    report = evaluate(cases, search, args.repeats, args.batch_size)
    report["mode"] = "local-reviewed" if args.labels else "synthetic-v1"
    report["encoder"] = MODEL_NAME if args.labels else "token-presence"
    print(json.dumps(report, indent=2, allow_nan=False))
    result = report["overall"]
    return (
        int(result["false_suggestions"] > 0 or result["top1_accuracy"] != 1)
        if not args.labels
        else 0
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=16)
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as error:  # noqa: BLE001 - do not print validation input or file paths
        print("Benchmark failed:", type(error).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
