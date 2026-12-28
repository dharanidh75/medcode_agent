import logging
import os
import pickle
from contextlib import asynccontextmanager

import faiss
from ranking import MODEL_NAME, SYSTEMS, exact_map
from fastapi import FastAPI, HTTPException
from schemas import SearchRequest, ConceptResult
from retrieval import retrieve, InvalidCategory, IndexUnavailable


INDEX_DIR = "data"


# Globals to hold models and indexes
model = None
indexes = {
    "diagnoses": {"faiss": None, "metadata": None},
    "procedures": {"faiss": None, "metadata": None},
    "medications": {"faiss": None, "metadata": None},
}


def load_index(domain: str):
    domain_path = os.path.join(INDEX_DIR, domain)
    if not os.path.exists(domain_path):
        logging.warning("missing_index domain=%s", domain)
        return False

    faiss_path = os.path.join(domain_path, "faiss_index.bin")
    metadata_path = os.path.join(domain_path, "metadata.pkl")

    if os.path.exists(faiss_path) and os.path.exists(metadata_path):
        index = faiss.read_index(faiss_path)
        with open(metadata_path, "rb") as f:
            meta = pickle.load(f)
        allowed = {SYSTEMS[domain]}
        if domain == "diagnoses":
            allowed.add("ICD-10-CM")
        if (
            meta.get("domain", domain) != domain
            or meta.get("model", MODEL_NAME) != MODEL_NAME
            or meta.get("system", SYSTEMS[domain]) not in allowed
            or index.metric_type != faiss.METRIC_INNER_PRODUCT
            or not index.ntotal
            or index.ntotal != len(meta["codes"])
            or index.ntotal != len(meta["descriptions"])
            or index.ntotal != meta["bm25"].corpus_size
        ):
            raise IndexUnavailable()
        meta["exact"] = exact_map(meta["descriptions"])
        indexes[domain] = {"faiss": index, "metadata": meta}
        return True
    return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    global model
    logging.info("model_loading")
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(MODEL_NAME)
        for domain in indexes:
            try:
                load_index(domain)
            except Exception as exc:
                logging.error(
                    "index_failed domain=%s type=%s", domain, type(exc).__name__
                )
        logging.info("model_loaded")
    except Exception as e:
        logging.error("model_load_failed type=%s", type(e).__name__)
    yield


app = FastAPI(
    title="Local Model Service (MedEmbed-large-v0.1 + FAISS Multi-Domain)",
    lifespan=lifespan,
)


@app.get("/health")
async def health_check():
    if model is None:
        return {"status": "degraded", "message": "Embedding model not loaded"}
    loaded = {
        k: v["faiss"] is not None and bool(v["metadata"]) for k, v in indexes.items()
    }
    return {
        "status": "ok" if any(loaded.values()) else "degraded",
        "service": "local_model",
        "indexes": loaded,
    }


@app.post("/search", response_model=list[ConceptResult])
def search(request: SearchRequest):
    if model is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    try:
        return retrieve(request.queries, model, indexes, faiss.normalize_L2)
    except InvalidCategory:
        raise HTTPException(
            status_code=422, detail="Unsupported concept category"
        ) from None
    except IndexUnavailable:
        raise HTTPException(
            status_code=503, detail="Required index unavailable"
        ) from None


@app.get("/ready")
async def readiness():
    """Require the complete CM/PCS/RxNorm set for the release probe."""
    if model is None:
        raise HTTPException(status_code=503, detail="Model unavailable")
    for domain, system in {**SYSTEMS, "diagnoses": "ICD-10-CM"}.items():
        entry = indexes.get(domain) or {}
        meta = entry.get("metadata") or {}
        if (
            entry.get("faiss") is None
            or not meta
            or meta.get("system", SYSTEMS[domain]) != system
        ):
            raise HTTPException(status_code=503, detail="Required indexes unavailable")
    return {"status": "ready"}
