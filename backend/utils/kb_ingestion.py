"""
AWS Bedrock Knowledge Base Document Ingestion & Synchronization Engine.

Uploads multi-tenant company documents to designated S3 prefixes and triggers
AWS Bedrock Knowledge Base synchronization and vector indexing jobs.
"""

from backend.core.aws import * 

