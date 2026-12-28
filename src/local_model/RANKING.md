# M5 retrieval

Start the updated backend and model service together. Existing trusted M1 indexes can be loaded from their original directories. Rebuild from trusted source data to store domain and model metadata and align BM25 tokenization. Only load locally generated pickle files.

The bundled diagnosis input is labeled ICD-10 2019. The diagnosis and symptom routes therefore report ICD-10 by default. For ICD-10-CM, prepare a verified release of active codes as UTF-8 CSV with code and description headers. Stop the service and back up the current diagnosis index before replacing it. From src/local_model run

```sh
python indexer.py --domain diagnoses --cm --input /path/to/verified.csv
```

Restart the service after successful indexing. Running the default setup script again restores the bundled vocabulary. Procedures use the procedure index and medications use the RxNorm index. The configured vocabulary label reflects the supplied dataset. File format checks cannot attest to its provenance.

The API retains confidence_score for compatibility. It measures retrieval support on a 0–1 scale. Unique normalized exact descriptions receive 1. Hybrid scores combine cosine similarity (45%), query token coverage (40%) and positive BM25 rank (15%). Numeric and selected qualifier mismatches are excluded. Ties, conflicting exact codes and insufficient support yield no suggestion and are retained for review. Every suggestion needs human verification. Thresholds are heuristics without clinical calibration.

Run python -m unittest test_retrieval in the model environment. The comparison uses four synthetic terms, distracting context, fixed vectors, FAISS and BM25. It isolates ranking behavior. Before clinical use evaluate against independently reviewed labels per vocabulary, including no-match examples, and report top-1 accuracy, recall at six and abstention rate.
