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

from backend.core.config import *  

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

    context = LLMContext(tools=[]) 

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


    return task 