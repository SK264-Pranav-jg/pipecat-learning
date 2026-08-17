"""Tenant persona storage + auto-extraction from the knowledge base.

`extract_persona_fields` is the single code path behind two triggers:
- automatic, fired by `services/rag/ingest.py` after every KB upload/delete
  so the bot's persona always reflects the tenant's *current* document set
- manual, fired by the `/api/company/{name}/generate-persona` endpoint's
  "Auto-generate" button

Both call this function; neither duplicates its logic.
"""

import json

from pipecat.services.aws.llm import AWSBedrockLLMService, AWSBedrockLLMSettings
from pipecat.processors.aggregators.llm_context import LLMContext
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import (
    AWS_ACCESS_KEY_ID,
    AWS_REGION,
    AWS_SECRET_ACCESS_KEY,
    AWS_SESSION_TOKEN,
    MAIN_MODEL_ID,
    RAG_BACKEND_DEFAULT,
)
from backend.db.models import Tenant
from backend.services.rag.ingest import get_read_backend

_EXTRACTION_QUERY = "product overview value proposition pricing benefits pain points solved case studies"

_EXTRACTION_SYSTEM_INSTRUCTION = """You extract a concise sales persona from raw product documentation.

You will be given excerpts from a company's knowledge base. Produce a JSON
object with exactly these keys, each a short plain-English string (1-2
sentences, no markdown):
- "value_proposition": what the product/service does and why it matters
- "primary_outcome": the main benefit a prospect gets from adopting it
- "pain_points": the customer problems it eliminates

If the excerpts don't mention something, write "" for that key. Reply with
ONLY the JSON object, no other text."""


def _llm_client() -> AWSBedrockLLMService:
    return AWSBedrockLLMService(
        aws_access_key=AWS_ACCESS_KEY_ID,
        aws_secret_key=AWS_SECRET_ACCESS_KEY,
        aws_session_token=AWS_SESSION_TOKEN,
        aws_region=AWS_REGION,
        settings=AWSBedrockLLMSettings(model=MAIN_MODEL_ID),
    )


async def extract_persona_fields(tenant_slug: str) -> dict[str, str]:
    """Retrieve the tenant's current KB content and ask the LLM to summarize it into persona fields.

    Returns {} (no-op) if retrieval turns up nothing — e.g. right after the
    tenant's last document was deleted, or before any document was ever
    uploaded — rather than asking the LLM to hallucinate a persona from
    nothing.
    """
    backend = get_read_backend(RAG_BACKEND_DEFAULT)
    chunks = await backend.retrieve(tenant_slug, _EXTRACTION_QUERY, top_k=8)
    if not chunks:
        return {}

    context = LLMContext(
        messages=[{"role": "user", "content": "Knowledge base excerpts:\n\n" + "\n\n---\n\n".join(chunks)}]
    )
    llm = _llm_client()
    raw = await llm.run_inference(context, system_instruction=_EXTRACTION_SYSTEM_INSTRUCTION)
    if not raw:
        return {}

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end == -1:
            return {}
        try:
            parsed = json.loads(raw[start : end + 1])
        except json.JSONDecodeError:
            return {}

    return {
        key: str(parsed[key])
        for key in ("value_proposition", "primary_outcome", "pain_points")
        if parsed.get(key)
    }


async def merge_persona(db: AsyncSession, tenant: Tenant, fields: dict[str, str]) -> Tenant:
    if not fields:
        return tenant
    tenant.persona = {**tenant.persona, **fields}
    db.add(tenant)
    await db.commit()
    await db.refresh(tenant)
    return tenant
