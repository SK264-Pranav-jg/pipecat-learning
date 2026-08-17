from pipecat.adapters.schemas.direct_function import tool_options
from pipecat.services.llm_service import FunctionCallParams


@tool_options(cancel_on_interruption=True)
async def retrieve_relevant_info(params: FunctionCallParams, query: str):
    """Retrieve specific information from the company's knowledge base.

    Call this whenever the prospect asks for something not already covered
    in your COMPANY KNOWLEDGE system prompt block — pricing, integration
    details, technical specs, contract terms, or any other detail you were
    not explicitly given. Do NOT call this for general "what does the
    product do" style questions; those should be answered directly from the
    system prompt.

    Args:
        query: The prospect's question, verbatim or lightly rephrased for
            search — not a keyword list.
    """
    call_ctx = params.app_resources

    chunks = await call_ctx.rag_backend.retrieve(call_ctx.tenant_slug, query, top_k=5)

    if not chunks:
        await params.result_callback(
            {"found": False, "content": "No relevant information found in the knowledge base."}
        )
        return

    await params.result_callback({"found": True, "content": "\n\n---\n\n".join(chunks)})
