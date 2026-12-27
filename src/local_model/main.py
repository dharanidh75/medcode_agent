import logging
import os
import pickle
from contextlib import asynccontextmanager

import faiss
import numpy as np
from fastapi import FastAPI, HTTPException
from schemas import SearchRequest, ConceptResult
from retrieval import retrieve, InvalidCategory, IndexUnavailable
from sentence_transformers import SentenceTransformer

INDEX_DIR = "data"
MODEL_NAME = "abhinand/MedEmbed-large-v0.1"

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
        indexes[domain]["faiss"] = faiss.read_index(faiss_path)
        with open(metadata_path, "rb") as f:
            indexes[domain]["metadata"] = pickle.load(f)
        return True
    return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    global model
    logging.info("model_loading")
    try:
        model = SentenceTransformer(MODEL_NAME)
        load_index("diagnoses")
        load_index("procedures")
        load_index("medications")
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
        return retrieve(request.queries, model, indexes, faiss.normalize_L2, np.argsort)
    except InvalidCategory:
        raise HTTPException(
            status_code=422, detail="Unsupported concept category"
        ) from None
    except IndexUnavailable:
        raise HTTPException(
            status_code=503, detail="Required index unavailable"
        ) from None
