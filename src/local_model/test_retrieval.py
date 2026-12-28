import numpy as np
import faiss
from rank_bm25 import BM25Okapi
from ranking import tokens, exact_map, positive_hits
from fastapi.testclient import TestClient
import main
from unittest.mock import patch
from unittest import TestCase
from unittest.mock import Mock
from schemas import SearchItem
from retrieval import retrieve, IndexUnavailable, InvalidCategory
from routing import domain_for, valid_hits


class RetrievalTests(TestCase):
    def test_domain(self):
        self.assertEqual(domain_for("symptoms"), "diagnoses")
        for category in ("diagnoses", "procedures", "medications"):
            self.assertEqual(domain_for(category), category)
        self.assertEqual(valid_hits([-1, 0, 9], 1), [0])

    def test_missing_index(self):
        with self.assertRaises(IndexUnavailable):
            retrieve(
                [SearchItem(concept="sample", category="medications")],
                Mock(),
                {"medications": {"faiss": None}, "diagnoses": Mock()},
                Mock(),
            )
        with self.assertRaises(InvalidCategory):
            retrieve(
                [SearchItem(concept="sample", category="invalid")],
                Mock(),
                {},
                Mock(),
            )

    def test_match(self):
        result = retrieve(
            [SearchItem(concept="example", category="procedures")],
            encoder(),
            {"procedures": catalog(["example"])},
            faiss.normalize_L2,
        )
        self.assertEqual(result[0].matched_code, "T0")
        self.assertEqual(result[0].candidates, [])

    def test_zero_bm25(self):
        self.assertEqual(positive_hits([0, 0, -1, float("nan")]), [])
        self.assertEqual(positive_hits([0, 1, 4, 1]), [2, 1, 3])

    def test_abstain(self):
        for names, reason in [
            (["alpha", "beta"], "insufficient"),
            (["zz", "zz"], "ambiguous"),
        ]:
            item = SearchItem(concept="zz", category="symptoms")
            row = retrieve(
                [item], encoder(), {"diagnoses": catalog(names)}, faiss.normalize_L2
            )[0]
            self.assertEqual(row.match_basis, reason)
            self.assertIsNone(row.matched_code)

    def test_batch_isolation_and_order(self):
        model = encoder()
        indexes = {domain: catalog(["alpha", "beta"]) for domain in main.indexes}
        categories = ["symptoms", "procedures", "medications", "diagnoses"]
        queries = [
            dict(concept=f"line {i}", category=c, term="beta")
            for i, c in enumerate(categories)
        ]
        with patch.object(main, "model", model), patch.object(main, "indexes", indexes):
            result = TestClient(main.app).post("/search", json={"queries": queries})
        self.assertEqual(result.status_code, 200, result.text)
        rows = result.json()
        self.assertEqual([r["concept"] for r in rows], [q["concept"] for q in queries])
        self.assertEqual(
            [r["code_system"] for r in rows],
            ["ICD-10", "ICD-10-PCS", "RxNorm", "ICD-10"],
        )
        self.assertTrue(all(r["matched_code"] == "T1" for r in rows))
        self.assertEqual(model.encode.call_count, 3)

    def test_cm_reader(self):
        from indexer import parse_cm
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "fixture.csv"
            source.write_text("code,description\nX00,Sample\n")
            self.assertEqual(parse_cm(source), (["X00"], ["Sample"]))

    def test_conflicting_qualifiers(self):
        for term, target in [
            ("left sample", "right sample"),
            ("example 5 mg", "example 15 mg"),
            ("example", "example 15 mg"),
        ]:
            row = retrieve(
                [SearchItem(concept=term, category="medications")],
                encoder(),
                {"medications": catalog([target])},
                faiss.normalize_L2,
            )[0]
            self.assertEqual(row.match_basis, "insufficient")

    def test_exact_wins_and_unique(self):
        entry = catalog(["example test", "example", "example test"])
        row = retrieve(
            [SearchItem(concept="example", category="procedures")],
            encoder(),
            {"procedures": entry},
            faiss.normalize_L2,
        )[0]
        self.assertEqual(row.matched_code, "T1")
        self.assertEqual(row.match_basis, "exact")

    def test_benchmark(self):
        self.assertEqual(benchmark(), (1, 4))


def encoder():
    model = Mock()
    model.encode.side_effect = lambda terms, **kwargs: np.array(
        [[1.0, 0.0]] * len(terms), dtype="float32"
    )
    return model


def catalog(names):
    index = faiss.IndexFlatIP(2)
    vectors = np.array([[1.0, i] for i in range(len(names))], dtype="float32")
    faiss.normalize_L2(vectors)
    index.add(vectors)
    return {
        "faiss": index,
        "metadata": {
            "codes": [f"T{i}" for i in range(len(names))],
            "descriptions": names,
            "exact": exact_map(names),
            "bm25": BM25Okapi([tokens(n) for n in names]),
        },
    }


def benchmark():
    """Controlled distractor sentences. Baseline is M4 dense + sparse reciprocal ranks."""
    names = ["alpha", "beta", "gamma", "delta", "other", "extra", "filler"]
    entry = catalog(names)
    queries = [
        SearchItem(
            concept=f"alpha alpha (Concept: {name})", term=name, category="diagnoses"
        )
        for name in names[:4]
    ]
    old = 0
    for target, item in enumerate(queries):
        dense = entry["faiss"].search(np.array([[1.0, 0.0]], dtype="float32"), 20)[1][0]
        sparse = np.argsort(
            entry["metadata"]["bm25"].get_scores(item.concept.lower().split(" "))
        )[::-1][:20]
        scores = {}
        for hits in (valid_hits(dense.tolist(), len(names)), sparse):
            for i, idx in enumerate(hits):
                scores[idx] = scores.get(idx, 0) + 1 / (61 + i)
        old += int(max(scores, key=scores.get) == target)
    rows = retrieve(queries, encoder(), {"diagnoses": entry}, faiss.normalize_L2)
    return old, sum(row.matched_code == f"T{i}" for i, row in enumerate(rows))
