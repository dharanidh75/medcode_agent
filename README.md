# Nexora · MedCode Assist

**Health Team 004 · Tech for Good 2026 · GDG Coimbatore**

Medical coders need to find supporting text across discharge documents and distinguish current findings from historical, uncertain or negated mentions. MedCode Assist puts each suggested code beside its source evidence so a reviewer can approve, correct, flag or reopen it. A report becomes available only after all suggested codes have been reviewed.

**Use synthetic or properly de-identified documents only.** Suggestions require qualified human review. The synthetic benchmark measures software behavior. Clinical accuracy and suitability for billing have not been established.

## How it works

| Component | Responsibility |
| --- | --- |
| React and Vite | Supabase sign-in, uploads, queue, review history, dashboard and printable reports |
| FastAPI backend | Owner-scoped requests, PDF and image OCR, masking, extraction validation, review transactions and retries |
| Groq | Receives masked text for structured extraction. Masking can miss identifying details. |
| Private model service | MedEmbed, FAISS and BM25 rank candidates within the routed vocabulary |
| Supabase | Authentication and PostgreSQL storage of original extracted text, results and review history |

Diagnoses and symptoms use the configured diagnosis index. Procedures use ICD-10-PCS and medications use RxNorm. The bundled diagnosis setup uses ICD-10 2019. For ICD-10-CM, supply a verified release as described below. Retrieval scores indicate ranking support, not the probability that a code is correct.

## Local setup

Use Python 3.12, Node.js 24 with npm, Bash, Tesseract with English data, Poppler utilities and a Supabase test project. On Ubuntu install `tesseract-ocr tesseract-ocr-eng poppler-utils fonts-dejavu-core`. Run commands from the repository root.

### 1. Prepare environments

```bash
python3.12 -m venv src/backend/.venv
src/backend/.venv/bin/python -m pip install -r src/backend/requirements.txt 'reportlab>=4' 'Pillow>=10.1'
python3.12 -m venv src/local_model/.venv
src/local_model/.venv/bin/python -m pip install -r src/local_model/requirements.txt httpx==0.27.2
(cd src/frontend && npm ci)
cp -n src/backend/.env.example src/backend/.env
cp -n src/frontend/.env.example src/frontend/.env
```

ReportLab generates synthetic OCR fixtures. The model tests use HTTPX with the pinned FastAPI test client.

### 2. Configure Supabase and extraction

- Backend `SUPABASE_URL` and frontend `VITE_SUPABASE_URL` must point to the same project.
- Set `SUPABASE_KEY` to a backend-only Supabase secret or service-role key. Set `VITE_SUPABASE_ANON_KEY` to the public anon or publishable key. Everything prefixed with `VITE_` is exposed to the browser.
- Configure `GROQ_API_KEY`, `GROQ_MODEL`, `LOCAL_MODEL_SERVICE_URL=http://127.0.0.1:8001` and `CORS_ORIGINS` in the backend. Set `VITE_BACKEND_URL=http://localhost:8000` in the frontend.
- Create a registered email/password test account. Supply the PostgreSQL connection string as `DATABASE_URL` in the migration shell only. Back up an existing database before upgrading.

```bash
(cd src/backend && .venv/bin/python -m alembic upgrade head && .venv/bin/python -m alembic current)
```

Expected revision is `m2_ownership`. Legacy records without owners remain inaccessible. Never assign them to an arbitrary account.

### 3. Build trusted local indexes

For the bundled demo datasets run `bash setup_model.sh` once. This rebuilds the indexes and restores the ICD-10 2019 diagnosis vocabulary. For the full release check, replace the diagnosis index with a verified ICD-10-CM CSV after setup.

```bash
(cd src/local_model && .venv/bin/python indexer.py --domain diagnoses --cm --input /absolute/path/to/verified.csv)
```

See [ranking and dataset requirements](src/local_model/RANKING.md). Keep a backup of your indexes. Only load trusted, locally generated index files.

### 4. Start each service in a separate terminal

```bash
(cd src/local_model && .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8001)
(cd src/backend && .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000)
(cd src/frontend && npm run dev)
```

Open [the portal](http://localhost:5173), sign in and upload a synthetic note. Inspect the source and withheld findings before approving any suggestion. Use **Processed Records → Report** to print a completed review.

## Verification

Run `bash scripts/check_release.sh` for synthetic tests, retrieval benchmarks, frontend lint and the production build. See [release checks and rollback](RELEASE.md), [OCR tests](src/backend/tests/OCR.md) and [benchmark methodology](src/local_model/BENCHMARKS.md). Deployment is manual.
