import os 
from pathlib import Path 

#pipecat imports 
from pipecat.audio.vad.silero import SileroVADAnalyzer 
from pipecat.pipeline.pipeline import Pipeline 
from pipecat.workers.runner import WorkerRunner 
from pipecat.pipeline.worker import PipelineParams , PipelineWorker 
from pipecat.processors.aggregators.llm_context import LLMContext 
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair ,
    LLMUserAggregatorParams, 
)
from pipecat.runner.types import RunnerArguments 
from pipecat.runner.utils import create_transport 
from pipecat.transports.base_transport import BaseTransport , TransportParams 
from pipecat.transports.websocket.fastapi import FastAPIWebsocketTransport , FastAPIWebsocketParams 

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
from pipecat.services.cartesia.tts import CartesiaTTSService , CartesiaTTSSettings 

# sarvam services import 
from pipecat.services.sarvam.stt import SarvamSTTService , SarvamSTTSettings 
from pipecat.services.sarvam.tts import SarvamTTSService , SarvamTTSSettings 

# deepgram services import 
from pipecat.services.deepgram.stt import DeepgramSTTService , DeepgramSTTSettings 
from pipecat.services.deepgram.tts import DeepgramTTSService , DeepgramTTSSettings 

BACKEND_DIR = Path(__file__).resolve().parents[1]
AUDIO_DIR = BACKEND_DIR / "assets" / "resample_output.wav"

# rnn noise filter instance 
rnn_noise = RNNoiseFilter() 

transport_params = {
    "webrtc" : lambda : TransportParams(
        audio_in_enabled=True, 
        audio_out_enabled=True, 
        audio_in_filter=rnn_noise, 
        audio_in_sample_rate=16000, 
        audio_out_sample_rate=16000, 
        add_wav_header=True
        
    ) , 
    "vobiz" : lambda : FastAPIWebsocketParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        add_wav_header=False,
        serializer=VobizFrameSerializer , 
        audio_in_sample_rate=8000, 
        audio_out_sample_rate=8000, 
        audio_in_filter=rnn_noise, 
    )
}

mixer = SoundfileMixer(
    sound_files={
        "office" : str(AUDIO_DIR) , 
    } ,
    default_sound="office", 
    loop=True, 
    volume=2.0,
)


