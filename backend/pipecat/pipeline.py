"""Builds the STT/TTS-provider-agnostic conversation pipeline for one call.

Callers (server/routers/vobiz.py, server/routers/webrtc.py) construct a
transport themselves (Vobiz's serializer needs the negotiated `start` event
first; WebRTC's connection comes from the SDP offer/answer exchange) and pass
it in here along with the tenant persona + lead context for this call.
"""

from dataclasses import dataclass
from typing import Any

from pipecat.audio.filters.rnnoise_filter import RNNoiseFilter
from pipecat.pipeline.pipeline import Pipeline
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    AssistantTurnStoppedMessage,
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
    UserTurnStoppedMessage,
)
from pipecat.processors.frameworks.rtvi import RTVIServerMessageFrame
from pipecat.services.aws.llm import AWSBedrockLLMService, AWSBedrockLLMSettings
from pipecat.services.cartesia.stt import CartesiaSTTService, CartesiaSTTSettings
from pipecat.services.cartesia.tts import CartesiaTTSService, CartesiaTTSSettings, GenerationConfig
from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService, ElevenLabsRealtimeSTTSettings
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService, ElevenLabsTTSSettings
from pipecat.services.sarvam.stt import SarvamSTTService, SarvamSTTSettings
from pipecat.services.sarvam.tts import SarvamTTSService, SarvamTTSSettings
from pipecat.services.tts_service import TextAggregationMode
from pipecat.transcriptions.language import Language
from pipecat.transports.base_transport import BaseTransport

from backend.agent.prompt import build_system_prompt
from backend.agent.tools.end_call import end_call_tool
from backend.agent.tools.retrieval_tool import retrieve_relevant_info
from backend.core.config import (
    AWS_ACCESS_KEY_ID,
    AWS_REGION,
    AWS_SECRET_ACCESS_KEY,
    AWS_SESSION_TOKEN,
    CARTESIA_API_KEY,
    CARTESIA_MODEL,
    CARTESIA_VOICE_ID,
    ELEVENLABS_API_KEY,
    ELEVENLABS_VOICE_ID,
    MAIN_MODEL_ID,
    SARVAM_API_KEY,
    STT_PROVIDER,
    TTS_PROVIDER,
)
from backend.pipecat.transports import build_vad_analyzer
from backend.services.rag.ingest import get_read_backend


@dataclass
class CallContext:
    """Passed as `PipelineWorker(app_resources=...)` — reachable from every
    tool call via `FunctionCallParams.app_resources`, and from the
    `on_pipeline_finished` handler via `worker.app_resources`.
    """

    call_id: str
    tenant_id: str
    tenant_slug: str
    rag_backend: Any
    transcript: list[dict]


def _build_stt():
    if STT_PROVIDER == "elevenlabs":
        return ElevenLabsRealtimeSTTService(
            api_key=ELEVENLABS_API_KEY,
            settings=ElevenLabsRealtimeSTTSettings(filter_background_audio=True, language=Language.EN),
        )
    if STT_PROVIDER == "sarvam":
        return SarvamSTTService(
            api_key=SARVAM_API_KEY,
            settings=SarvamSTTSettings(language=Language.EN_IN, model="saaras:v3"),
        )
    # default: cartesia
    return CartesiaSTTService(
        api_key=CARTESIA_API_KEY,
        settings=CartesiaSTTSettings(model="ink-2", language=Language.EN),
    )


def _build_tts(persona: dict | None = None):
    voice_override = persona.get("voice_id") if persona else None

    if TTS_PROVIDER == "sarvam":
        voice = voice_override or "priya"
        return SarvamTTSService(
            api_key=SARVAM_API_KEY,
            text_aggregation_mode=TextAggregationMode.SENTENCE,
            settings=SarvamTTSSettings(model="bulbul:v3", language=Language.EN_IN, pace=1.1, voice=voice),
        )
    if TTS_PROVIDER == "elevenlabs":
        voice = voice_override or ELEVENLABS_VOICE_ID or "ZUrEGyu8GFMwnHbvLhv2"
        return ElevenLabsTTSService(
            api_key=ELEVENLABS_API_KEY,
            settings=ElevenLabsTTSSettings(model="eleven_flash_v2_5", voice=voice, speed=1.1),
        )
    # default: cartesia
    voice_id = voice_override or CARTESIA_VOICE_ID
    return CartesiaTTSService(
        api_key=CARTESIA_API_KEY,
        voice_id=voice_id,
        text_aggregation_mode=TextAggregationMode.SENTENCE,
        settings=CartesiaTTSSettings(model=CARTESIA_MODEL, generation_config=GenerationConfig(speed=1.1)),
    )


def build_pipeline(
    transport: BaseTransport,
    call_ctx: CallContext,
    persona: dict,
    lead_context: dict,
):
    """Returns (pipeline, call_ctx). `call_ctx.transcript` is mutated in place
    by the turn-stopped handlers below — read it from `on_pipeline_finished`.
    """
    stt = _build_stt()
    tts = _build_tts(persona)

    llm = AWSBedrockLLMService(
        aws_access_key=AWS_ACCESS_KEY_ID,
        aws_secret_key=AWS_SECRET_ACCESS_KEY,
        aws_session_token=AWS_SESSION_TOKEN,
        aws_region=AWS_REGION,
        settings=AWSBedrockLLMSettings(
            model=MAIN_MODEL_ID,
            system_instruction=build_system_prompt(persona, lead_context),
        ),
    )

    context = LLMContext(tools=[end_call_tool, retrieve_relevant_info])

    aggregator = LLMContextAggregatorPair(
        context=context,
        user_params=LLMUserAggregatorParams(vad_analyzer=build_vad_analyzer()),
    )

    async def _push_transcript_update(role: str, content: str, timestamp: str):
        if not content:
            return
        call_ctx.transcript.append({"role": role, "content": content, "timestamp": timestamp})
        await aggregator.user().push_frame(
            RTVIServerMessageFrame(
                data={"type": "transcript-update", "role": role, "content": content, "timestamp": timestamp}
            )
        )

    @aggregator.user().event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(agg, strategy, message: UserTurnStoppedMessage):
        await _push_transcript_update("user", message.content or "", message.timestamp)

    @aggregator.assistant().event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(agg, message: AssistantTurnStoppedMessage):
        await _push_transcript_update("assistant", message.content or "", message.timestamp)

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            aggregator.user(),
            llm,
            tts,
            transport.output(),
            aggregator.assistant(),
        ]
    )

    return pipeline, aggregator
