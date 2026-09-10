from pipecat.services.llm_service import FunctionCallParams 
from pipecat.adapters.schemas.direct_function import tool_options 

# @tool options 
async def retrieve_relevant_info(params : FunctionCallParams , 
                                query : str , 
                                k : int = 3 , 
                                ): 
    """
    Retrieve relevant context from the company's knowledge base to answer a
    lead's question raised during the conversation (product details,
    pricing, security, onboarding, eligibility, or any other topic present
    in the ingested document).

    CRITICAL RULE: When answering, use the EXACT product and company names provided in the
    retrieved documents. Do not artificially replace product names or invent features from memory.

    Once this tool returns results, treat them as ground truth and answer
    the lead's question directly using that content — do not dismiss the
    results as "not relevant" or fall back to a generic non-answer just
    because the topic differs from the sales persona's usual subject.

    Args:
        query:        The lead's question or topic to search for.
        company_name: The company whose knowledge base to search. This MUST
                      always be set to the value of client_company from the
                      current call context. Never leave it blank.
        k:            Number of relevant chunks to retrieve (default 4).

    Returns:
        A formatted string of the most relevant chunks, or a message
        indicating nothing relevant was found.
    """

