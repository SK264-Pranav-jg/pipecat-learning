from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from slugify import slugify
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.security import require_api_key
from backend.db.models import KBDocument, Tenant
from backend.db.session import get_db
from backend.services.persona import extract_persona_fields, merge_persona
from backend.services.rag.ingest import content_hash, delete_document, ingest_document, now_utc

router = APIRouter(tags=["knowledge-base"])


async def _get_or_create_tenant(db: AsyncSession, company_name: str) -> Tenant:
    slug = slugify(company_name)
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        tenant = Tenant(slug=slug, display_name=company_name)
        db.add(tenant)
        await db.commit()
        await db.refresh(tenant)
    return tenant


@router.post("/api/kb/upload")
async def upload_kb_document(
    company_name: str = Form(...),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(require_api_key),
):
    tenant = await _get_or_create_tenant(db, company_name)
    content = await file.read()

    result = await ingest_document(tenant.slug, file.filename, content)

    existing = await db.scalar(
        select(KBDocument).where(KBDocument.tenant_id == tenant.id, KBDocument.filename == file.filename)
    )
    if existing is None:
        existing = KBDocument(
            tenant_id=tenant.id,
            filename=file.filename,
            s3_key=f"kb-documents/{tenant.slug}/{file.filename}",
            size_bytes=len(content),
            content_hash=content_hash(content),
            last_modified=now_utc(),
        )
        db.add(existing)
    else:
        existing.size_bytes = len(content)
        existing.content_hash = content_hash(content)
        existing.last_modified = now_utc()

    existing.bedrock_kb_status = result.bedrock_status
    existing.bedrock_kb_job_id = result.bedrock_job_id
    existing.faiss_status = result.faiss_status
    await db.commit()

    extracted_persona = await extract_persona_fields(tenant.slug)
    if extracted_persona:
        await merge_persona(db, tenant, extracted_persona)

    return {
        "status": "ok",
        "filename": file.filename,
        "company_name": company_name,
        "ingestion_target": tenant.slug,
        "faiss_status": result.faiss_status,
        "aws_kb_status": result.bedrock_status,
        "extracted_persona": extracted_persona,
    }


@router.get("/api/kb/documents")
async def list_kb_documents(
    company_name: str,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(require_api_key),
):
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == slugify(company_name)))
    if tenant is None:
        return {"company_name": company_name, "documents": []}

    result = await db.execute(
        select(KBDocument).where(KBDocument.tenant_id == tenant.id).order_by(KBDocument.last_modified.desc())
    )
    docs = result.scalars().all()
    return {
        "company_name": company_name,
        "documents": [
            {"filename": d.filename, "size_bytes": d.size_bytes, "last_modified": d.last_modified.isoformat()}
            for d in docs
        ],
    }


@router.delete("/api/kb/documents")
async def delete_kb_document(
    company_name: str,
    filename: str,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(require_api_key),
):
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == slugify(company_name)))
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")

    doc = await db.scalar(
        select(KBDocument).where(KBDocument.tenant_id == tenant.id, KBDocument.filename == filename)
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    result = await delete_document(tenant.slug, filename)
    await db.delete(doc)
    await db.commit()

    extracted_persona = await extract_persona_fields(tenant.slug)
    if extracted_persona:
        await merge_persona(db, tenant, extracted_persona)

    return {
        "status": "deleted",
        "filename": filename,
        "company_name": company_name,
        "faiss_status": result.faiss_status,
        "aws_kb_status": result.bedrock_status,
        "extracted_persona": extracted_persona,
    }
