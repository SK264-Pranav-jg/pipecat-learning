from fastapi import APIRouter, Depends, HTTPException, Request, status
from slugify import slugify
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import RAG_BACKEND_DEFAULT
from backend.core.security import require_api_key
from backend.db.models import Tenant
from backend.db.session import get_db
from backend.services.persona import extract_persona_fields, merge_persona

router = APIRouter(tags=["companies"])


@router.get("/api/companies")
async def list_companies(db: AsyncSession = Depends(get_db), _: None = Depends(require_api_key)):
    result = await db.execute(select(Tenant).order_by(Tenant.display_name))
    tenants = result.scalars().all()
    return [{"slug": t.slug, "display_name": t.display_name} for t in tenants]


@router.get("/api/company/{name}")
async def get_company_persona(
    name: str, db: AsyncSession = Depends(get_db), _: None = Depends(require_api_key)
):
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == slugify(name)))
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    return tenant.persona


@router.post("/api/company/{name}/persona")
async def save_company_persona(
    name: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(require_api_key),
):
    persona = await request.json()
    slug = slugify(name)
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        tenant = Tenant(slug=slug, display_name=name, persona=persona)
        db.add(tenant)
    else:
        tenant.persona = {**tenant.persona, **persona}
    await db.commit()
    return {"status": "saved"}


@router.post("/api/company/{name}/generate-persona")
async def generate_company_persona(
    name: str, db: AsyncSession = Depends(get_db), _: None = Depends(require_api_key)
):
    slug = slugify(name)
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")

    fields = await extract_persona_fields(slug)
    if not fields:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No knowledge base content found to generate a persona from",
        )
    tenant = await merge_persona(db, tenant, fields)
    return fields
