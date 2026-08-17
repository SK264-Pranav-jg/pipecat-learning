"""Transport parameter factories.

Vobiz calls travel over `FastAPIWebsocketTransport` with a `VobizFrameSerializer`
built from the negotiated `start` event (see `parse_vobiz_start` usage in
`server/routers/vobiz.py` — the serializer can't be built until that event is
read, so there is no static factory for it here, only the plain
`TransportParams` shape browser WebRTC sessions use).
"""

from pipecat.audio.vad.silero import SileroVADAnalyzer, VADParams
from pipecat.transports.base_transport import TransportParams


def webrtc_transport_params() -> TransportParams:
    return TransportParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        audio_in_sample_rate=16000,
        audio_out_sample_rate=16000,
        audio_in_channels=1,
        audio_out_channels=1,
    )


def build_vad_analyzer() -> SileroVADAnalyzer:
    return SileroVADAnalyzer(
        params=VADParams(confidence=0.7, start_secs=0.2, stop_secs=0.2, min_volume=0.6)
    )
