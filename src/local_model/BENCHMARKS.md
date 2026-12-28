# M9 retrieval benchmarks

Run from `src/local_model` with the model environment activated.

```sh
python -m unittest test_retrieval test_benchmark
python benchmark.py --batch-size 18 --repeats 100
```

The synthetic-v1 regression gate uses invented terms and identifiers, a deterministic token encoder, FAISS, BM25 and the production retrieval function. Each vocabulary has three positive and three no-match cases. The set includes symptom routing, reordered terms, conflicting qualifiers, ties and cross-domain distractors. Exit 1 means a wrong or missing first choice or a false suggestion. Exit 2 means the run failed. These small fixtures cannot estimate clinical performance.

## Local evaluation

Use only synthetic or properly de-identified terms. Keep reviewed labels outside Git. Prepare the cached MedEmbed model and trusted local indexes as described in [RANKING.md](RANKING.md). Use independently reviewed, held-out examples with the same vocabulary release as the index. Record the dataset release, Git revision, hardware and batch size alongside aggregate results.

```sh
python benchmark.py --labels /private/reviewed.jsonl --batch-size 16 --repeats 10
```

Each UTF-8 line contains a single term. These examples show the format with fictional data.

```json
{"category":"diagnoses","system":"ICD-10-CM","term":"alpha pattern","expected":"d0"}
{"category":"medications","system":"RxNorm","term":"theta 10 mg","expected":null}
```

Use diagnoses or symptoms for ICD-10-CM or ICD-10, procedures for ICD-10-PCS and medications for RxNorm. Use null only for a reviewed no-match decision. Duplicate terms within a category are rejected. Vocabulary mismatches, incomplete batches and inconsistent repeated outputs fail the run. A completed local evaluation has no automatic clinical pass threshold. Every suggestion requires human review.

## Reading results

- Top-1 accuracy and recall at six use all positive labels, including missed suggestions. The first code and up to five alternatives count toward recall.
- Suggestion precision divides correct first choices by all suggestions. False suggestion rate uses only no-match labels. Abstention rate uses all labels. Undefined rates are null.
- The initial pass scores each label once. Timed repetitions measure warm batch retrieval including encoding and ranking. Latency uses nearest-rank percentiles. A smaller final batch counts as one batch. Throughput divides total timed queries by summed retrieval time.
- Timing excludes startup, OCR, LLM extraction, persistence, network and review. The backend regression suite separately exercises source evidence, negation, uncertainty and history. Retrieval support scores remain uncalibrated.
