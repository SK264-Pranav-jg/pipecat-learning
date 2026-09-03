import os 
from dotenv import load_dotenv 
from pathlib import Path

load_dotenv() 

# voice model api keys
ELEVENLABS_API_KEY= os.getenv("ELEVENLABS_API_KEY") 
SARVAM_API_KEY= os.getenv("SARVAM_API_KEY") 
CARTESIA_API_KEY= os.getenv("CARTESIA_API_KEY") 


# vobiz credentials 
VOBIZ_AUTH_ID=""
VOBIZ_AUTH_TOKEN="" 
PHONE_NUMBER="" 
WEBHOOK_URL=""

#AWS CREDS 
AWS_SESSION_TOKEN= os.getenv("AWS_SESSION_TOKEN") 
AWS_SECRET_ACCESS_KEY= os.getenv("AWS_SECRET_ACCESS_KEY") 
AWS_ACCESS_KEY_ID= os.getenv("AWS_ACCESS_KEY_ID") 
AWS_REGION= os.getenv("AWS_REGION") 


