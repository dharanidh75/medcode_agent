# MedCode Assist release checklist

Use a staging project and synthetic documents. Record the Git revision, dependency versions, index versions, test output and reviewer sign-off outside the repository. Do not attach credentials, source text, screenshots of private records or generated reports to logs or issues.

## Before release

1. Follow the [setup guide](README.md). Run `bash scripts/check_release.sh`. To use prebuilt environments set `BACKEND_PYTHON` and `MODEL_PYTHON` to absolute interpreter paths.
2. Verify the database backup and restore procedure on an isolated copy. Apply Alembic once from the migration shell. Confirm `m2_ownership` and check that the backend and frontend use the same Supabase project.
3. Verify the source, version and usage rights for all three vocabularies. Run the [reviewed-label benchmark](src/local_model/BENCHMARKS.md). Have a qualified reviewer assess errors and approve thresholds before clinical use. A synthetic pass alone does not establish accuracy.
4. Keep the unauthenticated model service private. Restrict access to the backend. Serve the portal and public API over HTTPS. Set exact browser origins and rebuild the frontend after changing Vite variables. Route browser deep links to `index.html` and keep API paths separate.
5. Review data handling for Supabase, Groq, logging, backups and report downloads. Disable request-body logging. Keep real patient data out of the system until the relevant reviews and approvals are complete.

## Probe behavior

```bash
curl -fsS http://127.0.0.1:8001/ready
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
```

- Backend `/health` checks liveness. Use it for restart decisions.
- Model `/ready` requires the encoder and loaded ICD-10-CM, ICD-10-PCS and RxNorm indexes. A demo ICD-10 index intentionally returns 503 here. Existing model `/health` remains available for partial configurations.
- Backend `/ready` checks configured Groq key and model name, OCR executables, private model readiness and zero-row reads of request and review schema columns. It returns 200 or 503. Each process shares a ten-second cache and a five-second dependency deadline. Allow a probe timeout above five seconds. No inference, auth login or database write is attempted.
- A 503 should stop traffic admission. Check configuration, model loading, migration state and connectivity. Do not loop restarts during a dependency outage.

## Staging checks

- Sign in with two separate test accounts. Confirm the second cannot open, retry, review or report on the first account's record. Confirm signed-out requests return 401.
- Process a text note and a mixed scanned PDF. Verify page evidence, withheld findings and route labels. Check that a provider failure is visible. Restore the provider and retry the same request. Restarted jobs can require manual retry after the six-minute interruption window.
- Save a partial review, reopen it and finish corrections. In a second tab submit a stale version and confirm a conflict without overwriting the saved revision. Verify history, dashboard totals and multi-page PDF output. Delete synthetic downloads when finished.
- Verify an actual Groq response and local embedding retrieval. Probe success cannot establish quota, credential validity, OCR language availability, coding accuracy or write permissions.

## Rollback

Stop new submissions and let active work finish. Preserve the failing revision and sanitized failure counts. Restore the prior compatible API, model artifacts and frontend together. M10 introduces no schema change. Never remove ownership policies to restore access. If a database restore is necessary, reconcile post-backup reviews before resuming writes. Repeat probes and staging checks before reopening traffic.
