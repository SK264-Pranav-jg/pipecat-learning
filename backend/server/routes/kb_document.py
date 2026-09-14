# fastapi imports 
from fastapi import APIRouter , HTTPException 
from typing import List , Optional 

# backend imports 
from backend.core.aws import * 


kb_docs_router = APIRouter(prefix="/knowledge-base",tags=["knowledge base"])





