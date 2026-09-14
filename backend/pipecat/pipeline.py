import os 
from pathlib import Path 
import logging 

#pipecat imports 
from pipecat.pipeline.pipeline import Pipeline 
from pipecat.workers.runner import WorkerRunner 
from pipecat.pipeline.worker import PipelineParams , PipelineWorker 
from pipecat.processors.aggregators.llm_context import LLMContext 
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair ,
    LLMUserAggregatorParams, 
    LLMContextFrame , 
)
from pipecat.runner.types import RunnerArguments 
from pipecat.runner.utils import create_transport 
from pipecat.transports.base_transport import BaseTransport , TransportParams 
from pipecat.transports.websocket.fastapi import FastAPIWebsocketTransport , FastAPIWebsocketParams 
from pipecat.transcriptions.language import Language
from pipecat.frames.frames import LLMMessagesAppendFrame , TTSSpeakFrame , LLMRunFrame

# rnn filter 
from pipecat.audio.filters.rnnoise_filter import RNNoiseFilter

# pipecat-vobiz import 
from pipecat.serializers.vobiz import VobizFrameSerializer , parse_vobiz_start 

# background ambience imports 
from pipecat.audio.mixers.soundfile_mixer import SoundfileMixer 

# aws llm 
from pipecat.services.aws.llm import AWSBedrockLLMService , AWSBedrockLLMSettings 

# eleven labs services import 
from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService , ElevenLabsRealtimeSTTSettings , CommitStrategy 
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService , ElevenLabsTTSSettings 

# cartesia services import 
from pipecat.services.cartesia.stt import CartesiaSTTService , CartesiaSTTSettings 
from pipecat.services.cartesia.tts import CartesiaTTSService , CartesiaTTSSettings , GenerationConfig

# sarvam services import 
from pipecat.services.sarvam.stt import SarvamSTTService , SarvamSTTSettings 
from pipecat.services.sarvam.tts import SarvamTTSService , SarvamTTSSettings 

# deepgram services import 
from pipecat.services.deepgram.stt import DeepgramSTTService , DeepgramSTTSettings 
from pipecat.services.deepgram.tts import DeepgramTTSService , DeepgramTTSSettings 

# VAD imports 
from pipecat.audio.vad.silero import SileroVADAnalyzer 
from pipecat.audio.vad.vad_analyzer import VADParams 

# backend imports 
from backend.core import config 
from backend.agents.tools.current import get_current_datetime 
from backend.agents.tools.end_call import dynamic_end_call  
from backend.pipecat.idle_handler import IdleHandler
from backend.agents.prompts import prompt 

logger = logging.getLogger(__name__) 

BACKEND_DIR = Path(__file__).resolve().parents[1]
AUDIO_DIR = BACKEND_DIR / "assets" / "resample_output.wav"

# rnn noise filter instance 
rnn_noise = RNNoiseFilter() 



transport_params = {
    # SmallWebRTC for browser sessions 
    "webrtc": lambda: TransportParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        audio_in_filter=rnn_noise,
        audio_in_sample_rate=16000,
        audio_out_sample_rate=16000,
        audio_out_mixer=SoundfileMixer(
            sound_files={"office": str(AUDIO_DIR)},
            default_sound="office",
            loop=True,
            volume=2.0,
        ),
    ),
    # Vobiz telephony — bidirectional 8kHz WebSocket stream
    # NOTE: serializer is NOT set here — VobizFrameSerializer needs stream_id
    # from the first Vobiz frame (parse_vobiz_start). It is constructed and
    # passed in FastAPIWebsocketTransport() directly inside the /ws handler.
    "vobiz": lambda: FastAPIWebsocketParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        add_wav_header=False,
        audio_in_sample_rate=8000,
        audio_out_sample_rate=8000,
        audio_in_filter=rnn_noise,
        audio_out_mixer=SoundfileMixer(
            sound_files={"office": str(AUDIO_DIR)},
            default_sound="office",
            loop=True,
            volume=2.0,
        ),
    ),
}


async def build_pipeline(
    transport , 
    call_id : str | None = None , 
    sample_rate : str | None = None , 
    system_prompt : str = "", 
    tenant_id : str | None = None , 
) -> PipelineWorker:

    # Per-call idle handler — must NOT be a module-level singleton
    idlehandler = IdleHandler()

    if config.STT_PROVIDER == "sarvam" : 
        logger.info("[pipeline] Sarvam STT chosen") 
        stt = SarvamSTTService(
            api_key=config.SARVAM_API_KEY, 
            mode="transcribe", 
            sample_rate=sample_rate,
            settings=SarvamSTTSettings(
                model="saaras:v4" , 
            )
        )
        logger.info("[pipeline] Sarvam STT initiated")

    elif config.STT_PROVIDER == "cartesia" : 
        logger.info("[pipeline] Cartiesia stt chosen")
        stt = CartesiaSTTService(
           api_key=config.CARTESIA_API_KEY , 
           sample_rate=sample_rate , 
            settings=CartesiaSTTSettings(
                model="ink-whisper" , 
            )
        )
        logger.info("[pipeline] cartesia stt initiated")
    
    else: 
        logger.info("[pipeline] elevenlabs stt chosen")
        stt = ElevenLabsRealtimeSTTService(
            api_key=config.ELEVENLABS_API_KEY , 
            commit_strategy=CommitStrategy.MANUAL , 
            include_timestamps=True , 
            sample_rate=sample_rate , 
            settings=ElevenLabsRealtimeSTTSettings(
                language=Language.EN , 
                model="scribe_v2_realtime",
            )
        ) 
        logging.info("[pipeline] elevenlabs stt initiated")

    if config.TTS_PROVIDER == "sarvam": 
        logging.info("[pipeline] Sarvam TTS chosen") 
        tts = SarvamTTSService(
            api_key=config.SARVAM_API_KEY, 
            pause_frame_processing=True, 
            sample_rate=sample_rate, 
            settings=SarvamTTSSettings(
                model="bubul:v3" , 
                pace=1.0 , 
                voice="priya", 
            )
        )
        logging.info("[pipeline] sarvam tts initiated")
    
    elif config.TTS_PROVIDER == "cartesia": 
        logging.info("[pipeline] cartesia tts chosen")
        tts = CartesiaTTSService(
            api_key=config.CARTESIA_API_KEY , 
            pause_frame_processing=True, 
            sample_rate=sample_rate , 
            model="sonic-3", 
        )
        logging.info("[pipeline] cartesia tts initiated")
    
    else: 
        logging.info("[pipeline] eleven labs tts chosen")
        tts = ElevenLabsTTSService(
            api_key=config.ELEVENLABS_API_KEY , 
            sample_rate=sample_rate , 
            settings=ElevenLabsTTSSettings(
                voice=config.ELEVENLABS_VOICE_ID , 
                speed=1.0, 
                model="eleven_flash_v2_5", 
            ), 
        )
    
    # silero vad builder 
    silero_vad = SileroVADAnalyzer(
        params=VADParams(
            confidence=0.7,      # Minimum confidence for voice detection
            start_secs=0.2,      # Time to wait before confirming speech start
            stop_secs=0.2,       # Time to wait before confirming speech stop
            min_volume=0.6,      # Minimum volume threshold
        )
    )


    # llm config in pipeline 
    llm = AWSBedrockLLMService(
        aws_access_key=config.AWS_ACCESS_KEY_ID , 
        aws_secret_key=config.AWS_SECRET_ACCESS_KEY,
        aws_session_token=config.AWS_SESSION_TOKEN,
        aws_region="ap-south-1",
        settings=AWSBedrockLLMService.Settings(
            model=config.AGENT_MODEL_ID, 
            enable_prompt_caching=True,
            # prompt to be added 
            system_instruction="" , 
            max_tokens=300,
        )
    )

    conversation_context = LLMContext(tools=[get_current_datetime , dynamic_end_call]) 

    user_aggregator , assistant_aggregator = LLMContextAggregatorPair(
        context=conversation_context, 
        user_params=LLMUserAggregatorParams(
            vad_analyzer=silero_vad , 
            # trigger idle handler after 5 seconds of silence 
            user_idle_timeout=5.0
        )
    )

    pipeline = Pipeline([
        transport.input(),
        stt,
        user_aggregator,
        llm,
        tts,
        transport.output(),       
        assistant_aggregator,
    ])


    worker = PipelineWorker(
        pipeline=pipeline , 
        name="Colca assistant" , 
        params=PipelineParams(
            enable_metrics=True,

        )
    )
    
    # @user_aggregator.event_handler("on_user_turn_idle")
    # async def on_user_turn_idle(aggregator): 
    #     """ remind the user """ 
    #     message = {
    #         "role" : "developer" , 
    #         "content" : "The user has been quiet for a while. Politely ask if they can hear you and if they are still there"
    #     }

    #     await aggregator.push_frame(LLMMessagesAppendFrame([message],run_llm=True))

    @user_aggregator.event_handler("on_user_turn_idle")
    async def on_user_turn_idle(aggregator): 
        await idlehandler.handle_idle(aggregator=aggregator)

    @user_aggregator.event_handler("on_user_turn_started") 
    async def on_user_turn_started(aggregator): 
        await idlehandler.reset()    

    @llm.event_handler("on_function_calls_started")
    async def on_function_calls_started(service , function_calls): 

        func_name = function_calls[0].function_name 
        if func_name in ["dynamic_end_call","get_current_datetime"]: 
            return 
        # retrieve message from the context aggregator  
        messages = user_aggregator.context().get_messages() 

        # Find the most recent user turn
        last_user_message = ""
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get("role") == "user":
                last_user_message = msg.get("content", "")
                break

         # Build an isolated context containing the user turn
        ack_context = LLMContext(messages=[
            {
                "role": "system",
                "content": (
                    "Generate a brief, natural filler acknowledgement (under 10 words) "
                    "letting the user know you are looking up the answer to their request. "
                    "Only return the phrase itself."
                ),
            },
            {
                "role": "user",
                "content": f"User asked: '{last_user_message}'. Tool being run: '{func_name}'.",
            },
        ])

        # Run the isolated completion and speak it
        acknowledgement = await service.run_inference(ack_context,max_tokens=20)
        if acknowledgement:
            await tts.queue_frame(TTSSpeakFrame(acknowledgement, append_to_context=False))
    
    @transport.event_handler("on_client_connected") 
    async def on_client_connected(transport , client): 
        logger.info("Client connected - starting the conversation") 
        greeting_instruction = {
            "role" : "developer" , 
            "content" : "Say Hello to the user , and introduce yourself , make it sound human" ,
        }
        await worker.queue_frames([LLMMessagesAppendFrame([greeting_instruction],run_llm=True)])
    
    return worker 
        