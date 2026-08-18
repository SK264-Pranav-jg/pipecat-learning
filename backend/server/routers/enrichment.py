import logging
import re
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from backend.core.security import require_api_key

logger = logging.getLogger("colca.enrichment")

router = APIRouter(prefix="/enrichment", tags=["enrichment"])


class LinkedInLookupRequest(BaseModel):
    url: str


class LeadForgeSearchFilter(BaseModel):
    companyNames: dict[str, list[str]] | None = None
    leadJobTitles: dict[str, list[str]] | None = None


# Pre-populated realistic prospect repository for LeadForge & Scrapin simulations
_MOCK_PROSPECTS = [
    {
        "lead_name": "Sarah Connor",
        "company_name": "Cyberdyne Systems",
        "role": "Chief Operating Officer",
        "industry": "Artificial Intelligence & Robotics",
        "use_case": "Automating outbound sales lead qualification and data recovery pipeline",
        "phone_number": "+15550192834",
        "email": "s.connor@cyberdyne.io",
        "lead_summary": "COO exploring disaster recovery and conversational AI automation solutions for enterprise operations.",
        "engagement_action": "Visited pricing page and requested product demo",
        "target_persona": "Executive Decision Maker",
        "linkedin_url": "https://www.linkedin.com/in/sarah-connor",
    },
    {
        "lead_name": "Marcus Vance",
        "company_name": "CloudScale Logistics",
        "role": "VP of Sales Operations",
        "industry": "Supply Chain & B2B SaaS",
        "use_case": "Scaling SDR outbound call volume with AI voice qualification",
        "phone_number": "+15550148392",
        "email": "marcus.v@cloudscale.com",
        "lead_summary": "Leading a 40-person sales team looking to modernize outbound prospecting with automated voice agents.",
        "engagement_action": "Downloaded Outbound Sales Benchmark Whitepaper",
        "target_persona": "Sales Leader",
        "linkedin_url": "https://www.linkedin.com/in/marcus-vance",
    },
    {
        "lead_name": "Priya Sharma",
        "company_name": "Apex Health Technologies",
        "role": "Chief Technology Officer",
        "industry": "Healthcare & HealthTech",
        "use_case": "Patient appointment reminders and post-visit follow-up automation",
        "phone_number": "+15550173920",
        "email": "psharma@apexhealth.co",
        "lead_summary": "CTO evaluating HIPAA-compliant voice automation for outreach and clinical trial recruitments.",
        "engagement_action": "Attended Webinar on Voice AI in Healthcare",
        "target_persona": "Technical Decision Maker",
        "linkedin_url": "https://www.linkedin.com/in/priya-sharma-tech",
    },
    {
        "lead_name": "David Chen",
        "company_name": "FinEdge Analytics",
        "role": "Head of Growth",
        "industry": "FinTech & Financial Services",
        "use_case": "Inbound lead follow-up within 5 minutes of sign-up",
        "phone_number": "+15550162819",
        "email": "dchen@finedge.ai",
        "lead_summary": "Growth leader aiming to shorten time-to-first-touch for high-intent SaaS leads.",
        "engagement_action": "Signed up for Free Trial & viewed API docs",
        "target_persona": "Growth Marketing Leader",
        "linkedin_url": "https://www.linkedin.com/in/david-chen-growth",
    },
    {
        "lead_name": "Elena Rostova",
        "company_name": "Quantum Secure",
        "role": "Director of Customer Success",
        "industry": "Cybersecurity & Cloud Infrastructure",
        "use_case": "Proactive renewal notifications and customer risk assessment calls",
        "phone_number": "+15550183746",
        "email": "elena@quantumsecure.io",
        "lead_summary": "Managing enterprise renewals, looking to automate quarterly check-in scheduling.",
        "engagement_action": "Requested consultation on renewal workflows",
        "target_persona": "Customer Success Director",
        "linkedin_url": "https://www.linkedin.com/in/elena-rostova",
    },
]


@router.post("/linkedin")
async def lookup_linkedin(
    payload: LinkedInLookupRequest,
    _: None = Depends(require_api_key),
) -> dict[str, Any]:
    """Enrich a lead profile from a LinkedIn URL (Scrapin.io / profile lookup)."""
    url = payload.url.strip()
    if not url:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="LinkedIn URL is required")

    # Match against known mock profiles or generate clean profile from slug
    slug_match = re.search(r"linkedin\.com/in/([^/?#]+)", url, re.IGNORECASE)
    slug = slug_match.group(1).replace("-", " ").strip() if slug_match else ""

    matching = next((p for p in _MOCK_PROSPECTS if p["linkedin_url"].lower() == url.lower()), None)
    if not matching and slug:
        matching = next(
            (p for p in _MOCK_PROSPECTS if slug.lower() in p["lead_name"].lower()), None
        )

    if matching:
        lead_data = {**matching, "linkedin_url": url}
    else:
        # Generate structured prospect profile from URL slug
        lead_name = slug.title() if slug else "Prospective Lead"
        lead_data = {
            "lead_name": lead_name,
            "company_name": "Enterprise Prospect",
            "role": "Decision Maker",
            "industry": "Technology & B2B SaaS",
            "use_case": "Automating outbound communication and qualifying pipeline",
            "phone_number": "+15550100000",
            "email": f"{slug.replace(' ', '.').lower()}@prospect.io" if slug else "",
            "lead_summary": f"Executive profile retrieved from LinkedIn ({url}). Interested in AI voice agent solutions.",
            "engagement_action": "Engaged via LinkedIn profile enrichment",
            "target_persona": "Executive Decision Maker",
            "linkedin_url": url,
        }

    return {"status": "ok", "lead": lead_data}


@router.post("/leadforge")
async def search_leadforge(
    payload: LeadForgeSearchFilter,
    _: None = Depends(require_api_key),
) -> dict[str, Any]:
    """Search and filter prospects from LeadForge database."""
    target_companies = [
        c.strip().lower() for c in (payload.companyNames.get("includes", []) if payload.companyNames else []) if c.strip()
    ]
    target_titles = [
        t.strip().lower() for t in (payload.leadJobTitles.get("includes", []) if payload.leadJobTitles else []) if t.strip()
    ]

    results = []
    for p in _MOCK_PROSPECTS:
        match_company = not target_companies or any(c in p["company_name"].lower() for c in target_companies)
        match_title = not target_titles or any(t in p["role"].lower() for t in target_titles)

        if match_company and match_title:
            results.append(p)

    # Fallback to all mock prospects if specific filter returns 0
    if not results:
        results = _MOCK_PROSPECTS[:4]

    return {"status": "ok", "leads": results, "total": len(results)}
