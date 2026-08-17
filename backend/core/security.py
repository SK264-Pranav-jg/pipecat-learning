import hmac

from fastapi import Depends, Header, HTTPException, status
from slugify import slugify
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import BACKEND_API_KEY
from backend.db.models import Tenant
from backend.db.session import get_db


async def require_api_key(x_api_key: str = Header(default="")) -> None:
    if not BACKEND_API_KEY or not hmac.compare_digest(x_api_key, BACKEND_API_KEY):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")


async def get_tenant(
    x_tenant_id: str = Header(..., alias="X-Tenant-ID"),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(require_api_key),
) -> Tenant:
    """Resolve (and lazily create) the tenant behind X-Tenant-ID.

    X-Tenant-ID carries the display name, not a stable id — the frontend
    lets users type/select a company name freely, so the first request for
    a never-seen name registers that tenant rather than 404ing.
    """
    display_name = x_tenant_id.strip()
    if not display_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="X-Tenant-ID header required")

    slug = slugify(display_name)

    existing = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    if existing:
        return existing

    stmt = (
        pg_insert(Tenant)
        .values(slug=slug, display_name=display_name)
        .on_conflict_do_nothing(index_elements=["slug"])
        .returning(Tenant)
    )
    result = await db.execute(stmt)
    tenant = result.scalar_one_or_none()
    if tenant is None:
        # Lost the insert race to a concurrent request — re-read.
        tenant = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    else:
        await db.commit()
    return tenant
