"""Legacy alias module — re-exports modern client implementations from
backend.services.vobiz_client.
"""

from backend.services.vobiz_client import (  # noqa: F401
    NoCallSlotAvailable,
    build_stream_xml,
    disconnect_call,
    place_call,
)
