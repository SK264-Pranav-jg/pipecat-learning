"""AWS Bedrock Knowledge Base RAG backend.

One shared, managed KB (`AWS_KB_ID`) backed by an S3 data source
(`AWS_KB_DATA_SOURCE_ID`). Tenant isolation is enforced two ways:

- At ingest time, every uploaded object gets a `.metadata.json` sidecar
  carrying `tenant_id` as a filterable metadata attribute (this is Bedrock
  KB's documented mechanism for per-object metadata:
  https://docs.aws.amazon.com/bedrock/latest/userguide/kb-data-source-metadata.html).
- At retrieve time, every query passes a `retrievalConfiguration` filter
  requiring `tenant_id == <tenant_slug>`, so a query can never surface another
  tenant's chunks even if ingestion metadata were ever missing/wrong.

boto3 has no first-class asyncio client, so calls are dispatched via
`asyncio.to_thread` rather than pulling in a second AWS SDK (aioboto3) for a
handful of call sites.
"""

import asyncio
import json

import boto3

from backend.core.config import (
    AWS_ACCESS_KEY_ID,
    AWS_KB_DATA_SOURCE_ID,
    AWS_KB_ID,
    AWS_REGION,
    AWS_SECRET_ACCESS_KEY,
    AWS_SESSION_TOKEN,
    S3_BUCKET,
)
from backend.services.rag.base import IngestResult, RAGBackend


def _boto_kwargs() -> dict:
    kwargs = {
        "aws_access_key_id": AWS_ACCESS_KEY_ID or None,
        "aws_secret_access_key": AWS_SECRET_ACCESS_KEY or None,
        "region_name": AWS_REGION,
    }
    if AWS_SESSION_TOKEN:
        kwargs["aws_session_token"] = AWS_SESSION_TOKEN
    return kwargs


def _s3_prefix(tenant_slug: str) -> str:
    return f"kb-documents/{tenant_slug}"


class BedrockKBBackend(RAGBackend):
    def __init__(self):
        self._agent_runtime = boto3.client("bedrock-agent-runtime", **_boto_kwargs())
        self._agent = boto3.client("bedrock-agent", **_boto_kwargs())
        self._s3 = boto3.client("s3", **_boto_kwargs())

    async def retrieve(self, tenant_slug: str, query: str, top_k: int = 5) -> list[str]:
        def _call():
            response = self._agent_runtime.retrieve(
                knowledgeBaseId=AWS_KB_ID,
                retrievalQuery={"text": query},
                retrievalConfiguration={
                    "vectorSearchConfiguration": {
                        "numberOfResults": top_k,
                        "filter": {"equals": {"key": "tenant_id", "value": tenant_slug}},
                    }
                },
            )
            return [
                result["content"]["text"]
                for result in response.get("retrievalResults", [])
                if result.get("content", {}).get("text")
            ]

        return await asyncio.to_thread(_call)

    async def ingest(self, tenant_slug: str, filename: str, content: bytes) -> IngestResult:
        if not S3_BUCKET or not AWS_KB_DATA_SOURCE_ID:
            return IngestResult(status="failed", detail="S3_BUCKET/AWS_KB_DATA_SOURCE_ID not configured")

        s3_key = f"{_s3_prefix(tenant_slug)}/{filename}"
        metadata_key = f"{s3_key}.metadata.json"
        metadata = {
            "metadataAttributes": {
                "tenant_id": {"value": {"type": "STRING", "stringValue": tenant_slug}, "includeForEmbedding": False}
            }
        }

        def _upload_and_sync():
            self._s3.put_object(Bucket=S3_BUCKET, Key=s3_key, Body=content)
            self._s3.put_object(
                Bucket=S3_BUCKET, Key=metadata_key, Body=json.dumps(metadata).encode("utf-8")
            )
            job = self._agent.start_ingestion_job(
                knowledgeBaseId=AWS_KB_ID, dataSourceId=AWS_KB_DATA_SOURCE_ID
            )
            return job["ingestionJob"]["ingestionJobId"]

        try:
            job_id = await asyncio.to_thread(_upload_and_sync)
            return IngestResult(status="syncing", job_id=job_id)
        except Exception as exc:  # noqa: BLE001 — surfaced to caller as ingest failure
            return IngestResult(status="failed", detail=str(exc))

    async def delete(self, tenant_slug: str, filename: str) -> IngestResult:
        if not S3_BUCKET or not AWS_KB_DATA_SOURCE_ID:
            return IngestResult(status="failed", detail="S3_BUCKET/AWS_KB_DATA_SOURCE_ID not configured")

        s3_key = f"{_s3_prefix(tenant_slug)}/{filename}"
        metadata_key = f"{s3_key}.metadata.json"

        def _delete_and_sync():
            self._s3.delete_object(Bucket=S3_BUCKET, Key=s3_key)
            self._s3.delete_object(Bucket=S3_BUCKET, Key=metadata_key)
            job = self._agent.start_ingestion_job(
                knowledgeBaseId=AWS_KB_ID, dataSourceId=AWS_KB_DATA_SOURCE_ID
            )
            return job["ingestionJob"]["ingestionJobId"]

        try:
            job_id = await asyncio.to_thread(_delete_and_sync)
            return IngestResult(status="syncing", job_id=job_id)
        except Exception as exc:  # noqa: BLE001
            return IngestResult(status="failed", detail=str(exc))
