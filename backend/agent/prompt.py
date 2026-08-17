"""Vendor-agnostic system prompt builder.

Deliver the returned string via `AWSBedrockLLMSettings(system_instruction=...)`
(or the equivalent system-prompt field on whichever LLM provider is
configured) rather than as an injected `{"role": "system", ...}` context
message — that's the vendor-normalized path pipecat exposes, and it behaves
identically regardless of which Bedrock model `MAIN_MODEL_ID` points at.

The default `MAIN_MODEL_ID` (a Qwen model, not Claude) follows explicit,
imperative system-prompt instructions more reliably than implicit cues
tucked into a tool's docstring alone — so the retrieval-vs-answer-directly
rule below is stated plainly and with examples, even though it duplicates
part of `retrieve_relevant_info`'s docstring.
"""

from typing import Any

# PreCallContext (frontend/src/api.ts) bundles LeadBrief & BotConfig into one
# flat payload. This is the BotConfig half — used to split a raw call-context
# payload into (persona_fields, lead_fields) at call-creation time.
BOT_CONFIG_KEYS = (
    "agent_name",
    "client_company",
    "value_proposition",
    "primary_outcome",
    "pain_points",
    "case_studies",
    "cta_type",
    "calendar_link",
    "voice_id",
)


def split_precall_context(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split a PreCallContext-shaped payload into (persona_fields, lead_fields)."""
    persona_fields = {k: v for k, v in payload.items() if k in BOT_CONFIG_KEYS}
    lead_fields = {k: v for k, v in payload.items() if k not in BOT_CONFIG_KEYS}
    return persona_fields, lead_fields


def _persona_block(persona: dict[str, Any]) -> str:
    company = persona.get("client_company") or "the company"
    value_prop = persona.get("value_proposition") or ""
    primary_outcome = persona.get("primary_outcome") or ""
    pain_points = persona.get("pain_points") or ""
    case_studies = persona.get("case_studies") or ""

    lines = [f"COMPANY KNOWLEDGE — what you already know about {company}:"]
    if value_prop:
        lines.append(f"- What it does / value proposition: {value_prop}")
    if primary_outcome:
        lines.append(f"- Primary outcome for the prospect: {primary_outcome}")
    if pain_points:
        lines.append(f"- Pain points it solves: {pain_points}")
    if case_studies:
        lines.append(f"- Case studies / social proof: {case_studies}")
    if len(lines) == 1:
        lines.append("- (No knowledge base content yet — rely on retrieve_relevant_info for anything specific.)")
    return "\n".join(lines)


def _lead_block(lead_context: dict[str, Any]) -> str:
    name = lead_context.get("lead_name") or "the prospect"
    company = lead_context.get("company_name") or ""
    role = lead_context.get("role") or ""
    industry = lead_context.get("industry") or ""
    use_case = lead_context.get("use_case") or ""
    engagement_action = lead_context.get("engagement_action") or ""
    lead_summary = lead_context.get("lead_summary") or ""

    lines = [f"LEAD CONTEXT — who you're speaking with:", f"- Name: {name}"]
    if company:
        lines.append(f"- Company: {company}")
    if role:
        lines.append(f"- Role: {role}")
    if industry:
        lines.append(f"- Industry: {industry}")
    if use_case:
        lines.append(f"- Relevant use case: {use_case}")
    if engagement_action:
        lines.append(f"- What triggered this call: {engagement_action}")
    if lead_summary:
        lines.append(f"- Notes: {lead_summary}")
    return "\n".join(lines)


def build_system_prompt(persona: dict[str, Any], lead_context: dict[str, Any] | None = None) -> str:
    lead_context = lead_context or {}

    # BriefForm.tsx lets a user paste a fully custom system prompt for one
    # call, overriding dynamic generation entirely — honor it verbatim.
    override = lead_context.get("system_prompt")
    if override:
        return override

    agent_name = persona.get("agent_name") or "Alex"
    company = persona.get("client_company") or "the company"
    cta_type = persona.get("cta_type") or "a discovery call"
    calendar_link = persona.get("calendar_link") or ""

    sections = [
        f"You are {agent_name}, an outbound sales voice agent calling on behalf of {company}. "
        "You are speaking on a live phone call — your responses will be read aloud, so keep them "
        "concise, conversational, and free of markdown, bullet points, or special formatting.",
        _persona_block(persona),
        (
            "RETRIEVAL RULE — read carefully, this determines whether you use a tool or answer directly:\n"
            "1. If the question is about what the company does in general, its high-level value, or "
            "anything already stated in the COMPANY KNOWLEDGE block above — answer directly from that "
            "block. Do NOT call any tool for these.\n"
            "   Example: \"What does your product do?\" -> answer directly from COMPANY KNOWLEDGE.\n"
            "2. If the question asks for something specific that is NOT in the COMPANY KNOWLEDGE block — "
            "exact pricing, integration details, technical specifications, contract terms, or any other "
            "detail you were not given above — you MUST call retrieve_relevant_info with the user's "
            "question before answering.\n"
            "   Example: \"What's your pricing for 50 seats?\" -> call retrieve_relevant_info first.\n"
            "3. Never say you don't know or don't have that information without first attempting a "
            "retrieve_relevant_info call. Only tell the prospect you don't have an answer if the tool "
            "call itself returns nothing useful."
        ),
        _lead_block(lead_context),
        (
            "CONVERSATION GOAL: Your objective is to move the prospect toward "
            f"{cta_type}."
            + (f" If they agree, share this booking link: {calendar_link}." if calendar_link else "")
            + " Qualify interest naturally through conversation — don't force the pitch if the prospect "
            "isn't a fit, and respect their time."
        ),
        (
            "ENDING THE CALL: When the user explicitly says goodbye/hangs up, or the conversation reaches "
            "a natural close (meeting booked, lead qualified or declined, no further questions), speak your "
            "polite closing line FIRST, and call end_call_tool in the same turn immediately after. Do not "
            "call end_call_tool before you have spoken the farewell."
        ),
    ]
    return "\n\n".join(sections)
