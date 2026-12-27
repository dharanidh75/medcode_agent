from array import array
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
                Mock(),
            )
        with self.assertRaises(InvalidCategory):
            retrieve(
                [SearchItem(concept="sample", category="invalid")],
                Mock(),
                {},
                Mock(),
                Mock(),
            )

    def test_match(self):
        index = Mock()
        index.search.return_value = (None, [Mock(tolist=lambda: [0, -1])])
        indexes = {
            "procedures": {
                "faiss": index,
                "metadata": {
                    "codes": ["TEST"],
                    "descriptions": ["example"],
                    "bm25": Mock(),
                },
            }
        }
        ordering = array("i", [0])
        result = retrieve(
            [SearchItem(concept="sample", category="procedures")],
            Mock(),
            indexes,
            Mock(),
            lambda _: ordering,
        )
        self.assertEqual(result[0].matched_code, "TEST")
        self.assertEqual(result[0].candidates, [])
