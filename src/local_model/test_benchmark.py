import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import faiss

import benchmark
from evaluation import Case, evaluate, metrics
from ranking import VERSION
from retrieval import IndexUnavailable, retrieve
from schemas import Candidate, ConceptResult


def label(expected="A"):
    return Case(
        category="diagnoses", system="ICD-10-CM", term="synthetic", expected=expected
    )


def answer(code="A", alternatives=()):
    return ConceptResult(
        concept="synthetic",
        matched_code=code,
        matched_description="fixture" if code else None,
        confidence_score=0.8 if code else 0,
        code_system="ICD-10-CM",
        ranking_version=VERSION,
        match_basis="hybrid" if code else "insufficient",
        candidates=[
            Candidate(code=c, description="fixture", score=0.5) for c in alternatives
        ],
    )


class Scoring(TestCase):
    def test_denominators(self):
        report = metrics(
            [
                (label(), answer()),
                (label(), answer("B", ["A"])),
                (label(), answer(None)),
                (label(None), answer("C")),
                (label(None), answer(None)),
            ]
        )
        self.assertEqual(report["top1_accuracy"], 0.333333)
        self.assertEqual(report["recall_at_6"], 0.666667)
        self.assertEqual(report["false_suggestion_rate"], 0.5)
        self.assertEqual(report["suggestion_precision"], 0.333333)
        self.assertEqual(report["abstention_rate"], 0.4)

    def test_undefined_rates(self):
        report = metrics([(label(None), answer(None))])
        self.assertIsNone(report["top1_accuracy"])
        self.assertIsNone(report["suggestion_precision"])
        self.assertEqual(report["false_suggestion_rate"], 0)

    def test_wrong_system_and_inconsistent_abstention(self):
        for row in (
            answer().model_copy(update={"code_system": "RxNorm"}),
            answer(None, ["A"]),
            answer("A", ["A"]),
        ):
            with self.assertRaises(ValueError):
                metrics([(label(), row)])
        with self.assertRaises(ValueError):
            Case(category="procedures", system="RxNorm", term="sample", expected=None)

    def test_failed_incomplete_or_unstable(self):
        def unavailable(batch):
            raise IndexUnavailable()

        with self.assertRaises(IndexUnavailable):
            evaluate([label()], unavailable)
        with self.assertRaises(ValueError):
            evaluate([label()], lambda batch: [])
        runs = iter([[answer()], [answer(None)]])
        with self.assertRaises(ValueError):
            evaluate([label()], lambda batch: next(runs))

    def test_latency_excludes_warmup(self):
        with patch(
            "evaluation.perf_counter_ns", side_effect=[0, 1000000, 2000000, 6000000]
        ):
            report = evaluate([label()], lambda batch: [answer()], 2)
        perf = report["performance"]
        self.assertEqual(perf["p50_batch_ms"], 1)
        self.assertEqual(perf["p95_batch_ms"], 4)
        self.assertEqual(perf["queries_per_second"], 400)
        self.assertEqual(report["overall"]["total"], 1)


class BenchmarkIntegration(TestCase):
    def test_all_routes(self):
        cases, model, indexes = benchmark.synthetic()
        report = evaluate(
            cases,
            lambda batch: retrieve(batch, model, indexes, faiss.normalize_L2),
            2,
            5,
        )
        self.assertEqual(report["performance"]["batches"], 8)
        self.assertEqual(len(report["by_system"]), 3)
        for group in report["by_system"].values():
            self.assertEqual(group["top1_hits"], 3)
            self.assertEqual(group["negatives"], 3)
            self.assertEqual(group["false_suggestions"], 0)
        for case in cases:
            self.assertNotIn(case.term, json.dumps(report))

    def test_error_is_sanitized(self):
        out, err = io.StringIO(), io.StringIO()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sensitive-fixture"
            path.write_text("private-sample", encoding="utf-8")
            with (
                patch.object(sys, "argv", ["benchmark", "--labels", str(path)]),
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                self.assertEqual(benchmark.main(), 2)
        self.assertFalse(out.getvalue())
        self.assertNotIn("private-sample", err.getvalue())
        self.assertNotIn("sensitive-fixture", err.getvalue())

    def test_local_label_path(self):
        from unittest.mock import Mock

        import main

        cases, model, indexes = benchmark.synthetic()
        factory = Mock(return_value=model)
        output = io.StringIO()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "fixtures.jsonl"
            path.write_text(
                "\n".join(c.model_dump_json() for c in cases), encoding="utf-8"
            )
            with (
                patch.dict(
                    sys.modules,
                    {"sentence_transformers": Mock(SentenceTransformer=factory)},
                ),
                patch.object(main, "load_index", return_value=True) as load,
                patch.object(main, "indexes", indexes),
                patch.object(
                    sys, "argv", ["benchmark", "--labels", str(path), "--repeats", "1"]
                ),
                redirect_stdout(output),
            ):
                self.assertEqual(benchmark.main(), 0)
                self.assertEqual(load.call_count, 3)
                factory.assert_called_once_with(
                    benchmark.MODEL_NAME, local_files_only=True
                )
        self.assertEqual(json.loads(output.getvalue())["overall"]["top1_hits"], 9)
