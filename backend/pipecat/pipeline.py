import asyncio
import logging 
import uuid 
import time 

from pipecat.transcriptions.language import Language 
from pipecat.pipeline.pipeline import Pipeline 
from pipecat.workers.runner import WorkerRunner
from pipecat.pipeline.worker import PipelineParams , PipelineWorker  
from pipecat.processors.aggregators.llm_context import LLMContext 
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair , LLMUserAggregatorParams 
)
from pipecat.runner.types import RunnerArguments 
from pipecat.runner.utils import create_transport 
from pipecat.transports.base_transport import BaseTransport, TransportParams 

from pipecat.services.aws.llm import AWSBedrockLLMService , AWSBedrockLLMSettings 
from pipecat.services.tts_service import TextAggregationMode
from pipecat.services.sarvam.stt import SarvamSTTService , SarvamSTTSettings 
from pipecat.services.sarvam.tts import SarvamTTSService , SarvamTTSSettings
from pipecat.services.cartesia.stt import CartesiaSTTService , CartesiaSTTSettings 
from pipecat.services.cartesia.tts import CartesiaTTSService , CartesiaTTSSettings , GenerationConfig
from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService , ElevenLabsRealtimeSTTSettings , CommitStrategy 
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService , ElevenLabsTTSSettings 
from pipecat.audio.vad.silero import SileroVADAnalyzer , VADParams 
from pipecat.frames.frames import TTSSpeakFrame , LLMRunFrame 

from backend.core.config import *  
from backend.agent.tools.retrieval_tool import retrieve_relevant_info 
from backend.agent.tools.end_call import end_call_tool

transport_params = {
    "webrtc" : lambda : TransportParams(
        audio_in_enabled = True , 
        audio_out_enabled = True , 
        audio_in_sample_rate=16000,
        audio_out_sample_rate=16000, 
        audio_in_channels=1,
        audio_out_channels=1,
    )
}

async def build_pipeline(
    transport , 
    call_id , 
): 

    session_id = str(uuid.uuid4()) 
    call_id = call_id or session_id 


    # STT service selection 
    if STT_PROVIDER == "elevenlabs": 
        stt = ElevenLabsRealtimeSTTService(
            api_key=ELEVENLABS_API_KEY , 
            settings=ElevenLabsRealtimeSTTSettings(
                filter_background_audio=True , 
                language=Language.EN,
            )
        ) 
    
    elif STT_PROVIDER == "cartesia": 
        stt = CartesiaSTTService(
            api_key=CARTESIA_API_KEY,
            settings=CartesiaSTTSettings(
                model="ink-2", 
                language=Language.EN, 
            )
        )

    elif STT_PROVIDER == "sarvam": 
        stt = SarvamSTTService(
            api_key=SARVAM_API_KEY,
            settings=SarvamSTTSettings(language=Language.EN_IN),
            model="saaras:v3"
        )

    # TTS provider 
    if TTS_PROVIDER == "cartesia": 
        tts = CartesiaTTSService(
            api_key=CARTESIA_API_KEY , 
            pause_frame_processing=True,
            voice_id=CARTESIA_VOICE_ID ,
            text_aggregation_mode=TextAggregationMode.SENTENCE , 
            settings=CartesiaTTSSettings(
                model="sonic-3-5",
                generation_config= GenerationConfig(
                    speed=1.1, 
                )
            )
        )
    
    elif TTS_PROVIDER == "sarvam": 
        tts = SarvamTTSService(
            api_key=SARVAM_API_KEY , 
            pause_frame_processing=True,
            text_aggregation_mode=TextAggregationMode.SENTENCE , 
            settings=SarvamTTSSettings(
                model="bulbul:v3", 
                language=Language.EN_IN,
                pace=1.1, 
                voice="priya",
            )
        )
    
    elif TTS_PROVIDER == "elevenlabs":
        tts = ElevenLabsTTSService(
            api_key=ELEVENLABS_API_KEY , 
            pause_frame_processing=True,
            settings=ElevenLabsTTSSettings(
                model="eleven_v3",
                voice=ELEVENLABS_VOICE_ID , 
                speed=1.1 ,
            )
        )
    

    # LLM / agent provider 

    aws_llm = AWSBedrockLLMService(
        aws_access_key=AWS_ACCESS_KEY_ID, 
        aws_secret_key=AWS_SECRET_ACCESS_KEY , 
        aws_session_token=AWS_SESSION_TOKEN, 
        aws_region=AWS_REGION ,
        settings=AWSBedrockLLMSettings(
            model=MAIN_MODEL_ID , 

        )
    )

    context = LLMContext(tools=[end_call_tool , retrieve_relevant_info]) 

    silero_vad = SileroVADAnalyzer(
        # sample rate to be adjusted 
        params=VADParams( 
            confidence=0.7 ,
            start_secs=0.2,
            stop_secs=0.2,
            min_volume=0.6 
        )
    )

    aggregator = LLMContextAggregatorPair(
        context=context, 
        user_params=LLMUserAggregatorParams(vad_analyzer=silero_vad)
    )

    pipeline = Pipeline([
        transport.input() , 
        stt , 
        aggregator.user() , 
        aws_llm , 
        tts , 
        transport.output() , 
        aggregator.assistant()
    ])

    task = PipelineWorker(pipeline=pipeline)

    # this adds some latency so change it to hardcoded responses if needed  
    @aws_llm.event_handler("on_function_calls_started")
    async def on_function_calls_started(service,funtion_calls): 
        func_name = function_calls[0].function_name 

        if func_name == "retrive_relevant_info": 
            ack_context = LLMContext(messages=[
                {
                    "role" : "system" , 
                    "content" : """Generate a brief , natural acknowledgement (max 10 words) for the user's request , 
                    Just an acknowledgement and that you are working on it and maybe tell me to hold on for a sec naturally based
                    on the context"""
                }, 
                { "role" : "user" , 
                "content" : f"Function being called {func_name}"},
            ])
            acknowledgement = await service.run_inference(ack_context) 
            if acknowledgement: 
                await tts.queue_frame(TTSSpeakFrame(acknowledgement))
    
    @aws_llm.event_handler("on_client_connected") 
    async def on_client_connected(transport,websocket): 
        context.add_message({
            "role" : "system" , 
            "content" : "Hello",
        })
        await tts.queue_frames([LLMRunFrame()])

    return task 