from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    Query,
    Request,
    UploadFile,
)
from fastapi.concurrency import run_in_threadpool

from .auth import current_owner
from .config import settings
from .documents import read_document
from .errors import ServiceError
from .reporting import Report
from .schemas import Review, SubmitRequest
from .services import CodingService

router = APIRouter()


async def service(request: Request, owner: str = Depends(current_owner)):
    return request.app.state.build_service(owner)


Service = Annotated[CodingService, Depends(service)]


@router.get("/health")
async def health_check():
    return {"status": "ok", "service": "backend"}


async def enqueue(coding, tasks, text, name=None, document=None):
    rid, attempt = await coding.submit(text, name, document)
    tasks.add_task(coding.process, rid, text, document, attempt)
    return {"request_id": rid, "status": "pending"}


@router.post("/process")
async def submit_process(
    request: SubmitRequest, background_tasks: BackgroundTasks, coding: Service
):
    return await enqueue(coding, background_tasks, request.raw_text)


@router.post("/upload")
async def submit_upload(
    background_tasks: BackgroundTasks, file: UploadFile, coding: Service
):
    content = await file.read(settings.max_bytes + 1)
    if len(content) > settings.max_bytes:
        raise ServiceError(413, "Upload too large")
    name = (file.filename or "").replace("\\", "/").split("/")[-1]
    document = await run_in_threadpool(read_document, content, name)
    return await enqueue(coding, background_tasks, document.text, name, document)


@router.get("/requests")
async def get_requests(
    coding: Service, status: str | None = None, limit: int = Query(50, ge=1, le=500)
):
    return await coding.recent(status, limit)


@router.get("/requests/{request_id}")
async def get_request(request_id: str, coding: Service):
    return await coding.get(request_id)


@router.get("/corrections/reviewed-ids")
async def get_reviewed_ids(coding: Service):
    return await coding.reviewed_ids()


@router.post("/requests/{request_id}/corrections")
async def save_corrections(
    request_id: str,
    payload: list[Review],
    coding: Service,
    review_version: int | None = Header(None, alias="X-Review-Version", ge=0),
):
    return await coding.review(request_id, payload, review_version)


@router.get("/requests/{request_id}/reviews")
async def review_history(
    request_id: str,
    coding: Service,
    before: int | None = Query(None, ge=1),
    limit: int = Query(10, ge=1, le=50),
):
    return await coding.history(request_id, before, limit)


@router.get("/dashboard")
async def dashboard(coding: Service, limit: int = Query(100, ge=1, le=500)):
    return await coding.dashboard(limit)


@router.get("/requests/{request_id}/report", response_model=Report)
async def get_report(request_id: str, coding: Service):
    return await coding.report(request_id)


@router.post("/requests/{request_id}/retry")
async def retry(request_id: str, background_tasks: BackgroundTasks, coding: Service):
    text, document, attempt = await coding.retry(request_id)
    background_tasks.add_task(coding.process, request_id, text, document, attempt)
    return {"request_id": request_id, "status": "pending"}


@router.get("/queue")
async def queue(coding: Service):
    return await coding.queue()


@router.get("/ready")
async def readiness(request: Request):
    if not await request.app.state.readiness.check():
        raise ServiceError(503, "Service unavailable")
    return {"status": "ready"}
