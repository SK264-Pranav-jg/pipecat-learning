import os 
import boto3 
from botocore.config import Config 
from functools import lru_cache 
from typing import Any 

from backend.core import config


class AWSConnectionManager: 
    def __new__(cls) -> Any: 
        pass 
