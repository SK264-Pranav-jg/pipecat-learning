import asyncio
from pipecat.adapters.schemas.direct_function import tool_options
from pipecat.services.llm_service import FunctionCallParams 
import boto3 

@tool_options(cancel_on_interruption=True)
async def retrieve_relevant_info(params : FunctionCallParams , query : str): 
    """ retrieve relevant information from the knowledge base based on the user's query """ 
    client = boto3.client("bedrock-agent-runtime")



    
    