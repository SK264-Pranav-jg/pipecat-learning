import os 
from pathlib import Path 
from dotenv import load_dotenv 

load_dotenv(Path(__file__).resolve().parents[2]/".env",override=True)

# aws creds
AWS_ACCESS_KEY_ID=os.getenv("aws_access_key_id","")
AWS_SECRET_ACCESS_KEY=os.getenv("aws_secret_access_key","")
AWS_SESSION_TOKEN=os.getenv("aws_session_token","")
AWS_REGION=os.getenv("AWS_REGION","ap-south-1")

# knowledge base creds 
AWS_KB_ID = os.getenv("AWS_KB_ID", "9KL5IKFCBO")
EMBEDDING_MODEL_ID=os.getenv("EMBEDDING_MODEL_ID","amazon.titan-embed-text-v2:0")

# Main model ID 
MAIN_MODEL_ID: str = os.getenv("MAIN_MODEL_ID", "qwen.qwen3-32b-v1:0")

# cartesia configs
CARTESIA_API_KEY = os.getenv("CARTESIA_API_KEY", "")
CARTESIA_VOICE_ID = os.getenv("CARTESIA_VOICE_ID", "79a4250f-2177-4f18-a407-47b407086827")
CARTESIA_MODEL = os.getenv("CARTESIA_MODEL", "sonic-3.5")

# Postgres URL
POSTGRES_URL=os.getenv("POSTGRES_URL","")

# Redis (coordination / pubsub / semaphore only — never the system of record)
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Backend API key — gates all REST/SSE endpoints (see backend/core/security.py)
BACKEND_API_KEY = os.getenv("BACKEND_API_KEY", "test-secret-123")

# Global Vobiz concurrent-call cap (shared across all tenants for now — see
# services/concurrency.py's scope_resolver for how this flips to per-tenant).
CALL_CONCURRENCY_MAX = int(os.getenv("CALL_CONCURRENCY_MAX", "3"))
CALL_SLOT_TTL_SECS = int(os.getenv("CALL_SLOT_TTL_SECS", "30"))
CALL_SLOT_HEARTBEAT_SECS = int(os.getenv("CALL_SLOT_HEARTBEAT_SECS", "10"))

# RAG backend selection: "bedrock_kb" | "faiss_s3"
RAG_BACKEND_DEFAULT = os.getenv("RAG_BACKEND_DEFAULT", "bedrock_kb").lower().strip()

# S3 bucket used for: Bedrock KB data source uploads, FAISS index persistence,
# raw KB document storage.
S3_BUCKET = os.getenv("S3_BUCKET", "")
AWS_KB_DATA_SOURCE_ID = os.getenv("AWS_KB_DATA_SOURCE_ID", "")

# ── Vobiz Telephony ─────────────────────────────────────────────────────────
VOBIZ_AUTH_ID: str = os.getenv("VOBIZ_AUTH_ID", "")
VOBIZ_AUTH_TOKEN: str = os.getenv("VOBIZ_AUTH_TOKEN", "")
VOBIZ_PHONE_NUMBER: str = os.getenv("VOBIZ_PHONE_NUMBER", "")
VOBIZ_ENCODING: str = os.getenv("VOBIZ_ENCODING", "audio/x-mulaw")
VOBIZ_SAMPLE_RATE: int = int(os.getenv("VOBIZ_SAMPLE_RATE", "8000"))
WEBHOOK_ENDPOINT: str = os.getenv("WEBHOOK_ENDPOINT", "")

def get_public_url() -> str:
    """Returns the public HTTP/HTTPS base URL configured via WEBHOOK_ENDPOINT."""
    endpoint = WEBHOOK_ENDPOINT.strip()
    if not endpoint:
        raise ValueError("WEBHOOK_ENDPOINT environment variable is not configured")
    if endpoint.startswith("http://") or endpoint.startswith("https://"):
        return endpoint.rstrip("/")
    return f"https://{endpoint.rstrip('/')}"

# ── STT & TTS Provider Selection ──────────────────────────────────────────────
# Supported STT_PROVIDER options: "cartesia", "elevenlabs", "sarvam"
# Supported TTS_PROVIDER options: "cartesia", "elevenlabs", "sarvam"
STT_PROVIDER: str = os.getenv("STT_PROVIDER", "cartesia").lower().strip()
TTS_PROVIDER: str = os.getenv("TTS_PROVIDER", "cartesia").lower().strip()

# eleven labs configs
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "")

# sarvam configs
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")

# cartesia configs
CARTESIA_API_KEY = os.getenv("CARTESIA_API_KEY", "")
CARTESIA_VOICE_ID = os.getenv("CARTESIA_VOICE_ID", "79a4250f-2177-4f18-a407-47b407086827")
CARTESIA_MODEL = os.getenv("CARTESIA_MODEL", "sonic-3.5")


# path of the ambience file 
AMBIENCE_FILE_PATH = os.getenv("AMBIENCE_FILE_PATH", "backend/assets/office_chatter.mp3")