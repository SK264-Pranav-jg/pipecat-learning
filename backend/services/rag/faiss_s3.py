"""Self-rolled per-tenant FAISS RAG backend, persisted to S3.

Isolation here is physical, not filter-based: each tenant gets its own FAISS
index at `faiss/{tenant_slug}/index.faiss` in S3, so there's no shared index
a filter could fail to scope correctly.

FAISS's on-disk format is a local directory (`index.faiss` + `index.pkl`), so
each read/write round-trips through a temp directory: download from S3 (if
present) -> mutate locally with langchain_community's FAISS wrapper -> upload
back to S3. This is the standard pattern for FAISS + object storage since
FAISS itself has no native S3 support.
"""

import asyncio
import io
import tempfile
from pathlib import Path

import boto3
from langchain_aws import BedrockEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter

from backend.core.config import (
    AWS_ACCESS_KEY_ID,
    AWS_REGION,
    AWS_SECRET_ACCESS_KEY,
    AWS_SESSION_TOKEN,
    EMBEDDING_MODEL_ID,
    S3_BUCKET,
)
from backend.services.rag.base import IngestResult, RAGBackend

_INDEX_NAME = "index"


def extract_text_from_file(filename: str, content: bytes) -> str:
    """Extract plain text from uploaded files (.pdf, .txt, .md, etc.)."""
    lower_name = filename.lower()
    if lower_name.endswith(".pdf"):
        try:
            import pypdf

            reader = pypdf.PdfReader(io.BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages]
            return "\n\n".join(p for p in pages if p.strip())
        except Exception:
            pass

    # Fallback to UTF-8 / latin-1 decoding
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("latin-1", errors="ignore")


def _boto_kwargs() -> dict:
    kwargs = {
        "aws_access_key_id": AWS_ACCESS_KEY_ID or None,
        "aws_secret_access_key": AWS_SECRET_ACCESS_KEY or None,
        "region_name": AWS_REGION,
    }
    if AWS_SESSION_TOKEN:
        kwargs["aws_session_token"] = AWS_SESSION_TOKEN
    return kwargs


def _s3_index_prefix(tenant_slug: str) -> str:
    return f"faiss/{tenant_slug}"


class FaissS3Backend(RAGBackend):
    def __init__(self):
        boto_kw = _boto_kwargs()
        self._s3 = boto3.client("s3", **boto_kw)
        self._bedrock_client = boto3.client("bedrock-runtime", **boto_kw)
        self._embeddings = BedrockEmbeddings(client=self._bedrock_client, model_id=EMBEDDING_MODEL_ID)
        self._splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)

    def _download_index(self, tenant_slug: str, local_dir: Path) -> FAISS | None:
        prefix = _s3_index_prefix(tenant_slug)
        try:
            for suffix in (".faiss", ".pkl"):
                self._s3.download_file(
                    S3_BUCKET, f"{prefix}/{_INDEX_NAME}{suffix}", str(local_dir / f"{_INDEX_NAME}{suffix}")
                )
        except Exception:
            return None
        return FAISS.load_local(
            str(local_dir), self._embeddings, index_name=_INDEX_NAME, allow_dangerous_deserialization=True
        )

    def _upload_index(self, index: FAISS, tenant_slug: str, local_dir: Path) -> None:
        index.save_local(str(local_dir), index_name=_INDEX_NAME)
        prefix = _s3_index_prefix(tenant_slug)
        for suffix in (".faiss", ".pkl"):
            self._s3.upload_file(str(local_dir / f"{_INDEX_NAME}{suffix}"), S3_BUCKET, f"{prefix}/{_INDEX_NAME}{suffix}")

    async def retrieve(self, tenant_slug: str, query: str, top_k: int = 5) -> list[str]:
        def _call() -> list[str]:
            with tempfile.TemporaryDirectory() as tmp:
                index = self._download_index(tenant_slug, Path(tmp))
                if index is None:
                    return []
                docs = index.similarity_search(query, k=top_k)
                return [doc.page_content for doc in docs]

        return await asyncio.to_thread(_call)

    async def ingest(self, tenant_slug: str, filename: str, content: bytes) -> IngestResult:
        if not S3_BUCKET:
            return IngestResult(status="failed", detail="S3_BUCKET not configured")

        text = extract_text_from_file(filename, content)
        chunks = self._splitter.split_text(text)
        if not chunks:
            return IngestResult(status="failed", detail="Document produced no extractable text")

        def _call() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                local_dir = Path(tmp)
                index = self._download_index(tenant_slug, local_dir)
                metadatas = [{"source": filename} for _ in chunks]
                if index is None:
                    index = FAISS.from_texts(chunks, self._embeddings, metadatas=metadatas)
                else:
                    index.add_texts(chunks, metadatas=metadatas)
                self._upload_index(index, tenant_slug, local_dir)

        try:
            await asyncio.to_thread(_call)
            return IngestResult(status="synced")
        except Exception as exc:  # noqa: BLE001
            return IngestResult(status="failed", detail=str(exc))

    async def delete(self, tenant_slug: str, filename: str) -> IngestResult:
        """Rebuild the index excluding chunks whose `source` metadata matches `filename`.

        FAISS has no native "delete by metadata" — the documented approach is
        to drop matching ids (`index.delete(ids=...)` on FAISS's docstore) and
        re-save. We do that here rather than a full rebuild from scratch.
        """
        if not S3_BUCKET:
            return IngestResult(status="failed", detail="S3_BUCKET not configured")

        def _call() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                local_dir = Path(tmp)
                index = self._download_index(tenant_slug, local_dir)
                if index is None:
                    return
                ids_to_delete = [
                    doc_id
                    for doc_id, doc in index.docstore._dict.items()
                    if doc.metadata.get("source") == filename
                ]
                if ids_to_delete:
                    index.delete(ids=ids_to_delete)
                self._upload_index(index, tenant_slug, local_dir)

        try:
            await asyncio.to_thread(_call)
            return IngestResult(status="synced")
        except Exception as exc:  # noqa: BLE001
            return IngestResult(status="failed", detail=str(exc))
