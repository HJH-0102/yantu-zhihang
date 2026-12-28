import logging
import asyncio
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import api_router
from app.core.config import get_settings
from app.core.logging import CorrelationFilter, configure_logging
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.db.runtime_schema import ensure_runtime_schema
from app.db.migrations import upgrade_database
from app.services.demo import ensure_demo_data
from app.services.yanzhao_sync import sync_yanzhao_notifications
from app.services.personalized_resources import generate_resource_bundle
from app.models import ImportTask, ResourceBundle
from app.services.document_service import process_document
from app.search.fts_index import rebuild_fts_index
from app.search.vector_index import ensure_vector_index, index_missing_documents
from sqlalchemy import select

settings = get_settings()


def _resume_import_task(task_id: int) -> None:
    with SessionLocal() as db:
        process_document(db, task_id)


def _build_missing_vector_index() -> None:
    with SessionLocal() as db:
        document_count, chunk_count = index_missing_documents(db)
        logging.getLogger(__name__).info(
            "Local vector index updated: %s documents, %s chunks", document_count, chunk_count
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    for handler in logging.getLogger().handlers:
        handler.addFilter(CorrelationFilter())
    Base.metadata.create_all(bind=engine)
    applied_patches = ensure_runtime_schema(engine)
    migration_status = upgrade_database(engine)
    with SessionLocal() as db:
        ensure_demo_data(db)
        indexed_chunks = rebuild_fts_index(db)
        ensure_vector_index(db)
        db.commit()
    if applied_patches:
        logging.getLogger(__name__).info("Applied schema compatibility patches: %s", ", ".join(applied_patches))
    logging.getLogger(__name__).info("Backend initialized")
    logging.getLogger(__name__).info("Local CJK full-text index ready: %s chunks", indexed_chunks)
    logging.getLogger(__name__).info("Database migration status: %s", migration_status)
    background_jobs = []
    if "test" not in str(settings.data_dir).lower():
        async def delayed_sync():
            await asyncio.sleep(.8)
            try:
                await sync_yanzhao_notifications()
            except Exception:
                logging.getLogger(__name__).exception("YanZhao notification sync failed")
        background_jobs.append(asyncio.create_task(delayed_sync()))
        with SessionLocal() as db:
            interrupted = list(db.scalars(select(ResourceBundle.id).where(
                ResourceBundle.status.in_({"queued", "running"}),
            )).all())
            interrupted_imports = list(db.scalars(select(ImportTask.id).where(
                ImportTask.status.in_({"pending", "running"}),
                ImportTask.cancelled.is_(False),
            )).all())
        for bundle_id in interrupted:
            background_jobs.append(asyncio.create_task(generate_resource_bundle(bundle_id)))
        for task_id in interrupted_imports:
            background_jobs.append(asyncio.create_task(asyncio.to_thread(_resume_import_task, task_id)))
        background_jobs.append(asyncio.create_task(asyncio.to_thread(_build_missing_vector_index)))
    yield
    for job in background_jobs:
        if not job.done():
            job.cancel()


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def session_and_correlation(request: Request, call_next):
    correlation_id = request.headers.get("x-correlation-id", str(uuid.uuid4()))
    public_path = request.method == "OPTIONS" or request.url.path in {
        "/api/v1/health",
        "/docs",
        "/openapi.json",
    }
    if not public_path and request.url.path.startswith("/api/"):
        if request.headers.get("x-session-token") != settings.api_token:
            return JSONResponse(
                status_code=401,
                content={
                    "error": "invalid_session",
                    "message": "本地会话令牌无效",
                    "correlation_id": correlation_id,
                },
            )
    response = await call_next(request)
    response.headers["x-correlation-id"] = correlation_id
    return response


app.include_router(api_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"name": "YanTu AI Backend", "docs": "/docs"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=False)
