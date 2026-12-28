import logging
from contextlib import asynccontextmanager

import httpx
from app.config import settings
from app.controllers import router
from app.errors import ServiceError
from app.providers import Providers
from app.readiness import Readiness
from app.repository import RequestRepository
from app.services import CodingService
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(timeout=30) as client:
        app.state.config = settings
        app.state.http = client
        providers = Providers(client, settings)
        app.state.readiness = Readiness(
            RequestRepository(client, settings, "00000000-0000-0000-0000-000000000000"),
            providers,
            settings,
        )
        app.state.build_service = lambda owner: CodingService(
            RequestRepository(client, settings, owner), providers
        )
        yield


app = FastAPI(title="MedCode Assist Backend", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.origins),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization", "X-Review-Version"],
)
app.include_router(router)


@app.exception_handler(ServiceError)
async def expected(request, exc):
    return JSONResponse(
        {"detail": str(exc)},
        status_code=exc.status,
        headers={"WWW-Authenticate": "Bearer"} if exc.status == 401 else {},
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Invalid request fields"}, status_code=422)


@app.exception_handler(httpx.HTTPError)
@app.exception_handler(Exception)
async def unavailable(request, exc):
    logging.error("request_failed type=%s", type(exc).__name__)
    return JSONResponse({"detail": "Unable to complete request"}, status_code=503)


@app.middleware("http")
async def prevent_caching(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response
