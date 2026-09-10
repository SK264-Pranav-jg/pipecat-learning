"""
Vobiz CPaaS Telephony REST API Client.

Client helper for dispatching outbound phone calls and managing SIP call state via Vobiz REST API.
"""

import json 
import structlog 
import logging 
import urllib.parse 

import aiohttp 

from backend.core import config 

logger = logging.getLogger(__name__) 




