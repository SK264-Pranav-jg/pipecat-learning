export const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

// Dev-only: the backend gates /calls* behind a static X-API-Key header. In a
// real deployment this call would be made by the upstream server, not the
// browser — see the note in README about moving this behind a BFF.
const API_KEY = import.meta.env.VITE_API_KEY || 'test-secret-123'

export type Disposition =
  | 'Interested'
  | 'Not Interested'
  | 'Follow-up Required'
  | 'Meeting Booked'
  | 'Technical difficulties'
  | 'Call interrupted'
  | 'COMPLETED'
  | 'NOT_ANSWERED'
  | 'BUSY'
  | 'FAILED'
  | (string & {})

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
  email?: string
  location?: string
  company_domain?: string
  company_website?: string
  tenant_id?: string
}

export interface BotConfig {
  agent_name: string
  client_company: string
  value_proposition: string
  primary_outcome: string
  pain_points: string
  case_studies: string
  cta_type: string
  calendar_link: string
  voice_id?: string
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
  product_details?: Record<string, unknown>
  enriched_data?: Record<string, unknown>
  email?: string
  location?: string
  linkedin_url?: string
  photo_url?: string
  company_domain?: string
  company_website?: string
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
  tenant_id?: string
  phone_number: string | null
  lead_context: LeadContext | null
  started_at: string
  ended_at: string
  outcome: Disposition | null
  created_at: string
}

export interface CallInsights {
  call_id: string
  session_id?: string
  tenant_id?: string
  phone_number: string | null
  started_at?: string
  ended_at?: string
  created_at?: string
  transcript: string
  outcome: Disposition | null
  telco_status?: string | null
  telco_code?: string | null
  call_duration_secs?: number | null
  ai_summary: AiSummary | null
  summary_pending?: boolean
  lead_context: LeadContext | null
}

export interface LeadCallSummary {
  call_id: string
  tenant_id?: string
  started_at?: string
  ended_at?: string
  outcome: Disposition | null
  call_duration_secs?: number
  ai_summary: AiSummary | null
}

export interface LeadSummary {
  phone_number: string
  tenant_id?: string
  lead_context: LeadContext | null
  total_calls: number
  total_talk_secs: number
  latest_outcome: Disposition | null
  latest_sentiment: 'positive' | 'neutral' | 'negative' | null
  key_highlights: string[]
  calls: LeadCallSummary[]
}

function headers(tenantId?: string): HeadersInit {
  const h: HeadersInit = { 'Content-Type': 'application/json' }
  if (API_KEY) h['X-API-Key'] = API_KEY
  if (tenantId && tenantId.trim()) h['X-Tenant-ID'] = tenantId.trim()
  return h
}

export async function createCallContext(brief: PreCallContext): Promise<{ call_id: string }> {
  const res = await fetch(`${API_URL}/calls/context`, {
    method: 'POST',
    headers: headers(brief.client_company),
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
    headers: headers(brief.client_company),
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
    headers: headers(brief.client_company),
    body: JSON.stringify(brief),
  })
  if (!res.ok) {
    const detail = await res.json().catch(() => null)
    throw new Error(detail?.detail || `Failed to place the call (${res.status})`)
  }
  return res.json()
}
export const createOzonetelCall = createVobizCall

export async function listCalls(limit: number = 30, tenantId?: string): Promise<CallListItem[]> {
  const q = new URLSearchParams({ limit: String(limit) })
  if (tenantId && tenantId.trim()) q.set('tenant_id', tenantId.trim())
  const res = await fetch(`${API_URL}/calls?${q.toString()}`, { headers: headers(tenantId) })
  if (!res.ok) throw new Error(`Failed to list calls (${res.status})`)
  return res.json()
}

export async function getCallInsights(callId: string, tenantId?: string): Promise<CallInsights> {
  const q = tenantId && tenantId.trim() ? `?tenant_id=${encodeURIComponent(tenantId.trim())}` : ''
  const res = await fetch(`${API_URL}/calls/${callId}/insights${q}`, { headers: headers(tenantId) })
  if (!res.ok) throw new Error(`Failed to fetch insights (${res.status})`)
  return res.json()
}

export async function getLeadSummary(phoneNumber: string, tenantId?: string): Promise<LeadSummary> {
  const q = tenantId && tenantId.trim() ? `?tenant_id=${encodeURIComponent(tenantId.trim())}` : ''
  const res = await fetch(`${API_URL}/leads/${encodeURIComponent(phoneNumber)}/summary${q}`, { headers: headers(tenantId) })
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


export async function deleteCall(callId: string, tenantId?: string): Promise<void> {
  const q = tenantId && tenantId.trim() ? `?tenant_id=${encodeURIComponent(tenantId.trim())}` : ''
  const res = await fetch(`${API_URL}/calls/${callId}${q}`, {
    method: 'DELETE',
    headers: headers(tenantId),
  })
  if (!res.ok && res.status !== 404) {
    throw new Error(`Failed to delete call (${res.status})`)
  }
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

// ── Real-Time Call Event Stream (SSE) ───────────────────────────────────────

export interface CallEvent {
  type: 'CALL_CONNECTED' | 'CALL_DISCONNECTED' | 'SUMMARY_READY'
  call_id: string
  insights?: CallInsights
  started_at?: string
  ended_at?: string
  tenant_id?: string
  telco_status?: string
  telco_code?: string
  outcome?: Disposition
}

/**
 * Subscribes to real-time Server-Sent Events (SSE) for a specific call.
 * Returns a cleanup unsubscribe function to close the EventSource.
 */
export function subscribeToCallEvents(
  callId: string,
  onEvent: (event: CallEvent) => void,
  tenantId?: string
): () => void {
  const q = new URLSearchParams()
  if (tenantId && tenantId.trim()) q.set('tenant_id', tenantId.trim())
  if (API_KEY) q.set('api_key', API_KEY)

  const url = `${API_URL}/calls/${encodeURIComponent(callId)}/events?${q.toString()}`
  const es = new EventSource(url)

  es.onmessage = (e) => {
    try {
      const data = JSON.parse(e.data) as CallEvent
      onEvent(data)
    } catch (err) {
      console.error('[SSE] Failed to parse call event:', err)
    }
  }

  es.onerror = () => {
    // If the stream closes or encounters an error, close the EventSource
    es.close()
  }

  return () => {
    es.close()
  }
}

export async function uploadKBDocument(companyName: string, file: File): Promise<{
  status: string
  filename: string
  company_name: string
  ingestion_target: string
  faiss_status: string
  aws_kb_status: string
  extracted_persona: {
    value_proposition?: string
    primary_outcome?: string
    pain_points?: string
  }
}> {
  const formData = new FormData()
  formData.append('company_name', companyName)
  formData.append('file', file)
  const h: HeadersInit = {}
  if (API_KEY) h['X-API-Key'] = API_KEY

  const res = await fetch(`${API_URL}/api/kb/upload`, {
    method: 'POST',
    headers: h,
    body: formData,
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Document ingestion failed')
  }

  return res.json()
}

export async function listKBDocuments(companyName: string): Promise<{
  company_name: string
  documents: Array<{
    filename: string
    size_bytes: number
    last_modified: string
  }>
}> {
  const h: HeadersInit = {}
  if (API_KEY) h['X-API-Key'] = API_KEY
  const res = await fetch(`${API_URL}/api/kb/documents?company_name=${encodeURIComponent(companyName)}`, {
    headers: h,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to list documents')
  }
  return res.json()
}

export async function deleteKBDocument(companyName: string, filename: string): Promise<{
  status: string
  filename: string
  company_name: string
  faiss_status: string
  aws_kb_status: string
  extracted_persona?: {
    value_proposition?: string
    primary_outcome?: string
    pain_points?: string
  }
}> {
  const h: HeadersInit = {}
  if (API_KEY) h['X-API-Key'] = API_KEY
  const url = `${API_URL}/api/kb/documents?company_name=${encodeURIComponent(companyName)}&filename=${encodeURIComponent(filename)}`
  const res = await fetch(url, {
    method: 'DELETE',
    headers: h,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to delete document')
  }
  return res.json()
}

// ── Outbound Calling Campaigns API ──────────────────────────────────────────

export interface CampaignLead {
  id: string
  campaign_id: string
  tenant_id: string
  scheduled_order: number
  lead_name: string
  phone_number: string
  company_name?: string
  role?: string
  email?: string
  industry?: string
  use_case?: string
  custom_notes?: string
  engagement_action?: string
  call_id?: string
  call_uuid?: string
  call_status: 'queued' | 'dialing' | 'in_progress' | 'summarizing' | 'completed' | 'no_answer' | 'failed' | 'cancelled' | 'interrupted'
  outcome?: Disposition | null
  sentiment?: 'positive' | 'neutral' | 'negative' | null
  call_duration_secs?: number | null
  attempts: number
  created_at: string
  started_at?: string | null
  ended_at?: string | null
}

export interface ActiveCallInfo {
  call_id: string
  lead_id: string
  lead_name: string
  company_name?: string
  role?: string
  phone_number: string
  call_status: 'dialing' | 'in_progress' | 'disconnected' | 'completed'
  started_at: string
  call_uuid?: string
}

export interface Campaign {
  id: string
  tenant_id: string
  name: string
  bot_config: BotConfig
  status: 'draft' | 'running' | 'paused' | 'completed' | 'cancelled'
  total_leads: number
  dialed_leads: number
  connected_leads: number
  completed_leads: number
  meeting_booked_count: number
  created_at: string
  started_at?: string | null
  ended_at?: string | null
  is_running?: boolean
  active_calls?: ActiveCallInfo[]
  leads?: CampaignLead[]
}

export interface CampaignEvent {
  type: 'CAMPAIGN_STARTED' | 'CAMPAIGN_PAUSED' | 'CAMPAIGN_STOPPED' | 'CAMPAIGN_COMPLETED' | 'LEAD_STATUS_CHANGED' | 'ACTIVE_CALLS_UPDATED' | 'CAMPAIGN_ERROR'
  campaign_id: string
  lead_id?: string
  call_id?: string
  call_status?: string
  lead_name?: string
  phone_number?: string
  outcome?: string
  sentiment?: string
  telco_status?: string
  telco_code?: string
  call_duration_secs?: number
  started_at?: string
  ended_at?: string
  active_calls?: ActiveCallInfo[]
  concurrency?: number
  stats?: {
    total: number
    dialed: number
    connected: number
    completed: number
    meeting_booked: number
  }
  status?: string
  cancelled_leads?: number
  error?: string
  timestamp?: string
}

export async function uploadCampaignCSV(
  file: File,
  name: string,
  tenantId: string,
  botConfig: BotConfig
): Promise<{ status: string; campaign_id: string; name: string; total_leads: number; campaign: any }> {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('name', name)
  formData.append('tenant_id', tenantId || 'default')
  formData.append('bot_config', JSON.stringify(botConfig))

  const h: HeadersInit = {}
  if (API_KEY) h['X-API-Key'] = API_KEY

  const res = await fetch(`${API_URL}/campaigns/upload`, {
    method: 'POST',
    headers: h,
    body: formData,
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to upload and process campaign CSV')
  }
  return res.json()
}

export async function listCampaigns(tenantId?: string): Promise<Campaign[]> {
  const q = tenantId && tenantId.trim() ? `?tenant_id=${encodeURIComponent(tenantId.trim())}` : ''
  const res = await fetch(`${API_URL}/campaigns${q}`, { headers: headers(tenantId) })
  if (!res.ok) throw new Error(`Failed to list campaigns (${res.status})`)
  return res.json()
}

export async function getCampaign(campaignId: string, tenantId?: string): Promise<Campaign> {
  const q = tenantId && tenantId.trim() ? `?tenant_id=${encodeURIComponent(tenantId.trim())}` : ''
  const res = await fetch(`${API_URL}/campaigns/${encodeURIComponent(campaignId)}${q}`, { headers: headers(tenantId) })
  if (!res.ok) throw new Error(`Failed to fetch campaign (${res.status})`)
  return res.json()
}

export async function startCampaign(campaignId: string, concurrency: number = 3): Promise<any> {
  const res = await fetch(`${API_URL}/campaigns/${encodeURIComponent(campaignId)}/start?concurrency=${concurrency}`, {
    method: 'POST',
    headers: headers(),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Failed to start campaign (${res.status})`)
  }
  return res.json()
}

export async function pauseCampaign(campaignId: string): Promise<any> {
  const res = await fetch(`${API_URL}/campaigns/${encodeURIComponent(campaignId)}/pause`, {
    method: 'POST',
    headers: headers(),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Failed to pause campaign (${res.status})`)
  }
  return res.json()
}

export async function resumeCampaign(campaignId: string, concurrency: number = 3): Promise<any> {
  const res = await fetch(`${API_URL}/campaigns/${encodeURIComponent(campaignId)}/resume?concurrency=${concurrency}`, {
    method: 'POST',
    headers: headers(),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Failed to resume campaign (${res.status})`)
  }
  return res.json()
}

export async function stopCampaign(campaignId: string): Promise<any> {
  const res = await fetch(`${API_URL}/campaigns/${encodeURIComponent(campaignId)}/stop`, {
    method: 'POST',
    headers: headers(),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Failed to stop campaign (${res.status})`)
  }
  return res.json()
}

export async function deleteCampaign(campaignId: string, tenantId?: string): Promise<void> {
  const q = tenantId && tenantId.trim() ? `?tenant_id=${encodeURIComponent(tenantId.trim())}` : ''
  const res = await fetch(`${API_URL}/campaigns/${encodeURIComponent(campaignId)}${q}`, {
    method: 'DELETE',
    headers: headers(tenantId),
  })
  if (!res.ok && res.status !== 404) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Failed to delete campaign (${res.status})`)
  }
}

export function getCampaignExportUrl(campaignId: string, tenantId?: string): string {
  const q = new URLSearchParams()
  if (tenantId && tenantId.trim()) q.set('tenant_id', tenantId.trim())
  if (API_KEY) q.set('api_key', API_KEY)
  return `${API_URL}/campaigns/${encodeURIComponent(campaignId)}/export?${q.toString()}`
}

export function subscribeToCampaignEvents(
  campaignId: string,
  onEvent: (event: CampaignEvent) => void
): () => void {
  const q = new URLSearchParams()
  if (API_KEY) q.set('api_key', API_KEY)

  const url = `${API_URL}/campaigns/${encodeURIComponent(campaignId)}/events?${q.toString()}`
  const es = new EventSource(url)

  es.onmessage = (e) => {
    try {
      const data = JSON.parse(e.data) as CampaignEvent
      onEvent(data)
    } catch (err) {
      console.error('[Campaign SSE] Failed to parse event:', err)
    }
  }

  es.onerror = () => {
    es.close()
  }

  return () => {
    es.close()
  }
}


