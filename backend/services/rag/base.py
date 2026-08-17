from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class IngestResult:
    status: str  # "synced" | "pending" | "failed"
    detail: str | None = None
    job_id: str | None = None


class RAGBackend(ABC):
    """Common interface for a tenant-isolated retrieval backend.

    Every method takes `tenant_slug` explicitly and must enforce isolation
    on it — no method may return or touch another tenant's data.
    """

    @abstractmethod
    async def retrieve(self, tenant_slug: str, query: str, top_k: int = 5) -> list[str]:
        """Return the top_k most relevant text chunks for `query`, scoped to `tenant_slug`."""

    @abstractmethod
    async def ingest(self, tenant_slug: str, filename: str, content: bytes) -> IngestResult:
        """Index `content` (raw document bytes) under `tenant_slug`."""

    @abstractmethod
    async def delete(self, tenant_slug: str, filename: str) -> IngestResult:
        """Remove a previously ingested document from the index."""
