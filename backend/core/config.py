import os 
from dotenv import load_dotenv 
from pathlib import Path

load_dotenv() 

# voice model api keys
ELEVENLABS_API_KEY= os.getenv("ELEVENLABS_API_KEY") 
SARVAM_API_KEY= os.getenv("SARVAM_API_KEY") 
CARTESIA_API_KEY= os.getenv("CARTESIA_API_KEY") 

# VOICE ID 
ELEVENLABS_VOICE_ID= os.getenv("ELEVENLABS_VOICE_ID")

# vobiz credentials 
VOBIZ_AUTH_ID = os.getenv("VOBIZ_AUTH_ID", "")
VOBIZ_AUTH_TOKEN = os.getenv("VOBIZ_AUTH_TOKEN", "")
VOBIZ_PHONE_NUMBER = os.getenv("VOBIZ_PHONE_NUMBER", "")
VOBIZ_ENCODING = os.getenv("VOBIZ_ENCODING", "audio/x-mulaw")  # mulaw = 8kHz G.711 for Vobiz
VOBIZ_SAMPLE_RATE = int(os.getenv("VOBIZ_SAMPLE_RATE", "8000"))  # must be int for XML content-type
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")

#AWS CREDS 
AWS_SESSION_TOKEN= os.getenv("AWS_SESSION_TOKEN") 
AWS_SECRET_ACCESS_KEY= os.getenv("AWS_SECRET_ACCESS_KEY") 
AWS_ACCESS_KEY_ID= os.getenv("AWS_ACCESS_KEY_ID") 
AWS_REGION= os.getenv("AWS_REGION") 

# Provider Selection 
STT_PROVIDER = os.getenv("STT_PROVIDER" , "elevenlabs")
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "elevenlabs")

# MODEL IDS 
AGENT_MODEL_ID=os.getenv("MAIN_MODEL_ID")
