from pipecat.services.llm_service import FunctionCallParams
from pipecat.adapters.schemas.direct_function import tool_options
from pipecat.frames.frames import EndWorkerFrame
    
@tool_options(cancel_on_interruption=True) 
async def end_call_tool(params : FunctionCallParams): 
    """Disconnects the current phone call.
    
    Call this tool IMMEDIATELY after speaking your final closing sentence when:
    1. The user explicitly requests to end or hang up the call (e.g., "Goodbye", "Hang up", "That's all").
    2. The primary goal of the conversation is completed (e.g., meeting booked, lead qualified or declined, survey finished).
    3. The user confirms they have no further questions and the conversation reaches a natural closing point.
    
    IMPORTANT: Speak your polite farewell message to the user FIRST, and then call this tool in the same turn. Do not pass any parameters.
    """

    await params.result_callback({"call_ended":True},)
    await params.llm.push_frame(EndWorkerFrame())




