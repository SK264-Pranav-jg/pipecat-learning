from dotenv import load_dotenv 
from pathlib import Path

load_dotenv() 

# voice model api keys
ELEVENLABS_API_KEY= os.getenv("ELEVENLABS_API_KEY") 
SARVAM_API_KEY= os.getenv("SARVAM_API_KEY") 
CARTESIA_API_KEY= os.getenv("CARTESIA_API_KEY") 
