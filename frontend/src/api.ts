export const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'
export const WS_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8000/ws'

// Dev-only: the backend gates /calls* behind a static X-API-Key header. In a
// real deployment this call would be made by the upstream server, not the
// browser — see the note in README about moving this behind a BFF.
const API_KEY = import.meta.env.VITE_API_KEY || ''

export type Disposition = 'Interested' | 'Not Interested' | 'Follow-up Required' | 'Meeting Booked'

export interface LeadBrief {
  lead_name: string
  company_name: string
  role: string
  industry: string
  use_case: string
  phone_number: string
  lead_summary: string
  first_name?: string
  engagement_action?: string
  target_persona?: string
  linkedin_url?: string
  photo_url?: string
  system_prompt?: string
}

export interface BotConfig {
  agent_name: string
  client_company: string
  value_proposition: string
  primary_outcome: string
  pain_points: string
  case_studies: string
  cta_type: string
  option_a: string
  option_b: string
  calendar_link: string
}

// Sent together as the PreCallContextRequest to /calls/context
export type PreCallContext = LeadBrief & BotConfig

export interface LeadContext {
  lead_name: string
  company_name: string
  role: string
  industry: string
  use_case: string
  phone_number: string
  lead_summary: string
  product_details: Record<string, unknown>
  enriched_data: Record<string, unknown>
}

export interface AiSummary {
  summary: string
  key_points: string[]
  key_highlights: string[]
  outcome: Disposition
  meeting_booked: boolean
  meeting_time: string | null
  lead_sentiment: 'positive' | 'neutral' | 'negative'
  next_steps: string
}

export interface CallListItem {
  call_id: string
  phone_number: string | null
  lead_context: LeadContext | null
  started_at: string
  ended_at: string
  outcome: Disposition | null
  created_at: string
}

export interface CallInsights {
  call_id: string
  session_id: string
  phone_number: string | null
  started_at: string
  ended_at: string
  transcript: string
  outcome: Disposition | null
  ai_summary: AiSummary
  lead_context: LeadContext | null
}

export interface LeadCallSummary {
  call_id: string
  started_at: string
  ended_at: string
  outcome: Disposition | null
  call_duration_secs: number
  ai_summary: AiSummary | null
}

export interface LeadSummary {
  phone_number: string
  lead_context: LeadContext | null
  total_calls: number
  total_talk_secs: number
  latest_outcome: Disposition | null
  latest_sentiment: 'positive' | 'neutral' | 'negative' | null
  key_highlights: string[]
  calls: LeadCallSummary[]
}

function headers(): HeadersInit {
  const h: HeadersInit = { 'Content-Type': 'application/json' }
  if (API_KEY) h['X-API-Key'] = API_KEY
  return h
}

export async function createCallContext(brief: PreCallContext): Promise<{ call_id: string }> {
  const res = await fetch(`${API_URL}/calls/context`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify(brief),
  })
  if (!res.ok) throw new Error(`Failed to prepare call context (${res.status})`)
  return res.json()
}

export async function lookupLinkedIn(url: string): Promise<any> {
  const res = await fetch(`${API_URL}/enrichment/linkedin`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify({ url }),
  })
  if (!res.ok) throw new Error(`LinkedIn lookup failed (${res.status})`)
  return res.json()
}

export async function searchLeadForge(filters: any): Promise<any> {
  const res = await fetch(`${API_URL}/enrichment/leadforge`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify(filters),
  })
  if (!res.ok) throw new Error(`LeadForge search failed (${res.status})`)
  return res.json()
}

export async function getPromptPreview(brief: PreCallContext): Promise<{ prompt: string, lead_context: any, client_config: any }> {
  const res = await fetch(`${API_URL}/calls/prompt-preview`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify(brief),
  })
  if (!res.ok) throw new Error(`Failed to generate prompt preview (${res.status})`)
  return res.json()
}

// Places a real outbound call via Vobiz CPaaS — the phone actually rings.
// Unlike createCallContext, this doesn't open a /ws connection itself:
// Vobiz dials the number, and once answered, hits the backend's
// /answer webhook, which is what opens the media websocket.
export async function createVobizCall(brief: PreCallContext): Promise<{ call_id: string }> {
  const res = await fetch(`${API_URL}/vobiz/calls`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify(brief),
  })
  if (!res.ok) {
    const detail = await res.json().catch(() => null)
    throw new Error(detail?.detail || `Failed to place the call (${res.status})`)
  }
  return res.json()
}
export const createOzonetelCall = createVobizCall

export async function listCalls(limit: number = 30): Promise<CallListItem[]> {
  const res = await fetch(`${API_URL}/calls?limit=${limit}`, { headers: headers() })
  if (!res.ok) throw new Error(`Failed to list calls (${res.status})`)
  return res.json()
}

export async function getCallInsights(callId: string): Promise<CallInsights> {
  const res = await fetch(`${API_URL}/calls/${callId}/insights`, { headers: headers() })
  if (!res.ok) throw new Error(`Failed to fetch insights (${res.status})`)
  return res.json()
}

export async function getLeadSummary(phoneNumber: string): Promise<LeadSummary> {
  const res = await fetch(`${API_URL}/leads/${encodeURIComponent(phoneNumber)}/summary`, { headers: headers() })
  if (!res.ok) throw new Error(`Failed to fetch lead summary (${res.status})`)
  return res.json()
}

export async function hangupVobizCall(callId: string): Promise<void> {
  const res = await fetch(`${API_URL}/vobiz/calls/${callId}/hangup`, {
    method: 'POST',
    headers: headers(),
  })
  if (!res.ok) throw new Error(`Failed to hang up (${res.status})`)
}
export const hangupOzonetelCall = hangupVobizCall


export async function deleteCall(callId: string): Promise<void> {
  const res = await fetch(`${API_URL}/calls/${callId}`, {
    method: 'DELETE',
    headers: headers(),
  })
  if (!res.ok) throw new Error(`Failed to delete call (${res.status})`)
}

export function wsUrlForCall(callId: string | null): string {
  if (!callId) return WS_URL
  const sep = WS_URL.includes('?') ? '&' : '?'
  return `${WS_URL}${sep}call_id=${encodeURIComponent(callId)}`
}

// ── Company registry ──────────────────────────────────────────────────────────

export interface CompanyEntry {
  slug: string
  display_name: string
}

/** List all companies registered in S3 manifest. */
export async function getCompanies(): Promise<CompanyEntry[]> {
  const res = await fetch(`${API_URL}/api/companies`, { headers: headers() })
  if (!res.ok) return []
  return res.json()
}

/** Fetch the saved bot persona for a company by display name (slugified server-side). */
export async function getCompany(name: string): Promise<Partial<BotConfig> | null> {
  const res = await fetch(`${API_URL}/api/company/${encodeURIComponent(name)}`, { headers: headers() })
  if (res.status === 404) return null
  if (!res.ok) throw new Error(`Failed to fetch company persona (${res.status})`)
  return res.json()
}

/** Save the bot persona to S3. */
export async function saveCompanyPersona(name: string, config: BotConfig): Promise<void> {
  const res = await fetch(`${API_URL}/api/company/${encodeURIComponent(name)}/persona`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify(config),
  })
  if (!res.ok) throw new Error(`Failed to save company persona (${res.status})`)
}

/** Auto-generate bot persona from FAISS index. */
export async function generateCompanyPersona(name: string): Promise<Partial<BotConfig>> {
  const res = await fetch(`${API_URL}/api/company/${encodeURIComponent(name)}/generate-persona`, {
    method: 'POST',
    headers: headers(),
  })
  if (!res.ok) throw new Error(`Failed to generate company persona (${res.status})`)
  return res.json()
}

