"""Post-call AI summary generation.

Runs once per call, right after `on_pipeline_finished` persists the raw
transcript. Produces the `AiSummary` shape `frontend/src/api.ts` expects
(summary, key_points, key_highlights, outcome, meeting_booked, meeting_time,
lead_sentiment, next_steps) via a one-shot Bedrock inference over the
transcript, then writes it back to the `calls` row and — if this call
belongs to a campaign lead — advances that lead's state machine to
`completed` and republishes campaign progress.
"""

import json
import logging
from datetime import datetime, timezone

from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.services.aws.llm import AWSBedrockLLMService, AWSBedrockLLMSettings
from sqlalchemy import select

import uuid
from backend.core.config import (
    AWS_ACCESS_KEY_ID,
    AWS_REGION,
    AWS_SECRET_ACCESS_KEY,
    AWS_SESSION_TOKEN,
    MAIN_MODEL_ID,
)
from backend.db.models import Call, Campaign, CampaignLead
from backend.db.session import async_session_factory
from backend.services.pubsub import call_channel, campaign_channel, publish_event
from backend.services.redis_client import get_redis

logger = logging.getLogger("colca.summary")

_SUMMARY_SYSTEM_INSTRUCTION = """You are a sales call analyst. You will be given the transcript of an \
outbound sales call between an AI voice agent and a prospect.

Produce a JSON object with exactly these keys:
- "summary": 2-3 sentence plain-English summary of the call
- "key_points": array of short strings, the main topics discussed
- "key_highlights": array of short strings, notable quotes or moments
- "outcome": one of "Interested", "Not Interested", "Follow-up Required", "Meeting Booked", "Technical difficulties", "Call interrupted"
- "meeting_booked": boolean
- "meeting_time": string (ISO-ish description) or null if no meeting was booked
- "lead_sentiment": one of "positive", "neutral", "negative"
- "next_steps": short plain-English description of what should happen next

Reply with ONLY the JSON object, no other text."""


def format_transcript(transcript: list[dict]) -> str:
    lines = []
    for turn in transcript:
        role = "Lead" if turn.get("role") == "user" else "Agent"
        content = turn.get("content", "")
        if content:
            lines.append(f"{role}: {content}")
    return "\n".join(lines) if lines else "(No conversation took place.)"


def _llm_client() -> AWSBedrockLLMService:
    return AWSBedrockLLMService(
        aws_access_key=AWS_ACCESS_KEY_ID,
        aws_secret_key=AWS_SECRET_ACCESS_KEY,
        aws_session_token=AWS_SESSION_TOKEN,
        aws_region=AWS_REGION,
        settings=AWSBedrockLLMSettings(model=MAIN_MODEL_ID),
    )


def _parse_summary_json(raw: str) -> dict | None:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end == -1:
            return None
        try:
            return json.loads(raw[start : end + 1])
        except json.JSONDecodeError:
            return None


def _fallback_summary(reason: str) -> dict:
    return {
        "summary": reason,
        "key_points": [],
        "key_highlights": [],
        "outcome": "Call interrupted",
        "meeting_booked": False,
        "meeting_time": None,
        "lead_sentiment": "neutral",
        "next_steps": "",
    }


async def generate_and_persist_summary(call_id: str, campaign_lead_id: str | None = None) -> None:
    call_uuid = uuid.UUID(call_id) if isinstance(call_id, str) else call_id
    async with async_session_factory() as db:
        call = await db.scalar(select(Call).where(Call.id == call_uuid))
        if call is None:
            logger.warning(f"[summary] call_id={call_id} not found, skipping")
            return

        if not call.transcript:
            ai_summary = _fallback_summary("Call disconnected or ended before conversation started.")
        else:
            transcript_text = format_transcript(call.transcript)
            context = LLMContext(messages=[{"role": "user", "content": f"Transcript:\n\n{transcript_text}"}])
            llm = _llm_client()
            raw = await llm.run_inference(context, system_instruction=_SUMMARY_SYSTEM_INSTRUCTION)
            ai_summary = _parse_summary_json(raw) if raw else None
            if ai_summary is None:
                ai_summary = _fallback_summary("Call completed; automatic summary unavailable.")

        call.ai_summary = ai_summary
        call.outcome = ai_summary.get("outcome")
        call.sentiment = ai_summary.get("lead_sentiment")
        await db.commit()

        redis = get_redis()
        await publish_event(
            redis,
            call_channel(str(call_uuid)),
            {
                "type": "SUMMARY_READY",
                "call_id": str(call_uuid),
                "insights": {
                    "call_id": str(call.id),
                    "tenant_id": str(call.tenant_id),
                    "phone_number": call.phone_number,
                    "started_at": call.started_at.isoformat() if call.started_at else None,
                    "ended_at": call.ended_at.isoformat() if call.ended_at else None,
                    "transcript": format_transcript(call.transcript),
                    "outcome": call.outcome,
                    "call_duration_secs": call.call_duration_secs,
                    "ai_summary": ai_summary,
                    "summary_pending": False,
                    "lead_context": call.lead_context,
                },
            },
        )

        if campaign_lead_id:
            lead_uuid = uuid.UUID(campaign_lead_id) if isinstance(campaign_lead_id, str) else campaign_lead_id
            lead = await db.scalar(select(CampaignLead).where(CampaignLead.id == lead_uuid))
            if lead is not None:
                lead.call_status = "completed"
                lead.outcome = call.outcome
                lead.sentiment = call.sentiment
                lead.call_duration_secs = call.call_duration_secs
                lead.ended_at = call.ended_at or datetime.now(timezone.utc)
                await db.commit()

                # Recalculate campaign counters in DB
                stats = None
                campaign = await db.get(Campaign, lead.campaign_id)
                if campaign is not None:
                    leads_result = await db.execute(
                        select(CampaignLead).where(CampaignLead.campaign_id == campaign.id)
                    )
                    all_leads = leads_result.scalars().all()
                    campaign.dialed_leads = sum(1 for l in all_leads if l.call_status != "queued")
                    campaign.connected_leads = sum(
                        1 for l in all_leads if l.call_status in ("in_progress", "summarizing", "completed")
                    )
                    campaign.completed_leads = sum(1 for l in all_leads if l.call_status == "completed")
                    campaign.meeting_booked_count = sum(1 for l in all_leads if l.outcome == "Meeting Booked")
                    await db.commit()

                    stats = {
                        "total": campaign.total_leads,
                        "dialed": campaign.dialed_leads,
                        "connected": campaign.connected_leads,
                        "completed": campaign.completed_leads,
                        "meeting_booked": campaign.meeting_booked_count,
                    }

                await publish_event(
                    redis,
                    campaign_channel(str(lead.campaign_id)),
                    {
                        "type": "LEAD_STATUS_CHANGED",
                        "campaign_id": str(lead.campaign_id),
                        "lead_id": str(lead.id),
                        "call_id": str(call_uuid),
                        "call_status": "completed",
                        "lead_name": lead.lead_name,
                        "phone_number": lead.phone_number,
                        "outcome": lead.outcome,
                        "sentiment": lead.sentiment,
                        "call_duration_secs": lead.call_duration_secs,
                        "ended_at": lead.ended_at.isoformat() if lead.ended_at else None,
                        "stats": stats,
                    },
                )
