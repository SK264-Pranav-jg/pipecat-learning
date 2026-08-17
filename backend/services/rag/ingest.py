"""Dual-write KB ingestion orchestration.

Every upload/delete writes to BOTH RAG backends (Bedrock KB + FAISS/S3)
independently, tracking each one's status separately on the `kb_documents`
row so a partial failure (e.g. Bedrock ingestion job fails but FAISS
succeeds) is visible rather than silently swallowed. The *read* path
(`retrieve_relevant_info`) only ever talks to whichever single backend is
configured via `RAG_BACKEND_DEFAULT` — this module is purely about keeping
both backends in sync on writes.
"""

import hashlib
from datetime import datetime, timezone

from backend.services.rag.base import RAGBackend
from backend.services.rag.bedrock_kb import BedrockKBBackend
from backend.services.rag.faiss_s3 import FaissS3Backend

_bedrock_kb_singleton: RAGBackend | None = None
_faiss_s3_singleton: RAGBackend | None = None


def get_bedrock_kb_backend() -> RAGBackend:
    global _bedrock_kb_singleton
    if _bedrock_kb_singleton is None:
        _bedrock_kb_singleton = BedrockKBBackend()
    return _bedrock_kb_singleton


def get_faiss_s3_backend() -> RAGBackend:
    global _faiss_s3_singleton
    if _faiss_s3_singleton is None:
        _faiss_s3_singleton = FaissS3Backend()
    return _faiss_s3_singleton


def get_read_backend(name: str) -> RAGBackend:
    if name == "faiss_s3":
        return get_faiss_s3_backend()
    return get_bedrock_kb_backend()


def content_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class DualWriteResult:
    def __init__(self, bedrock_status: str, faiss_status: str, bedrock_job_id: str | None):
        self.bedrock_status = bedrock_status
        self.faiss_status = faiss_status
        self.bedrock_job_id = bedrock_job_id


async def ingest_document(tenant_slug: str, filename: str, content: bytes) -> DualWriteResult:
    bedrock_result = await get_bedrock_kb_backend().ingest(tenant_slug, filename, content)
    faiss_result = await get_faiss_s3_backend().ingest(tenant_slug, filename, content)
    return DualWriteResult(
        bedrock_status=bedrock_result.status,
        faiss_status=faiss_result.status,
        bedrock_job_id=bedrock_result.job_id,
    )


async def delete_document(tenant_slug: str, filename: str) -> DualWriteResult:
    bedrock_result = await get_bedrock_kb_backend().delete(tenant_slug, filename)
    faiss_result = await get_faiss_s3_backend().delete(tenant_slug, filename)
    return DualWriteResult(
        bedrock_status=bedrock_result.status,
        faiss_status=faiss_result.status,
        bedrock_job_id=bedrock_result.job_id,
    )
