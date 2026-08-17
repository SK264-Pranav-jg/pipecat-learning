import { useState, useEffect, useRef, useCallback } from 'react'
import { Card, CardContent, Input, Textarea } from '@pipecat-ai/voice-ui-kit'
import { lookupLinkedIn, searchLeadForge, getCompanies, getCompany, saveCompanyPersona, generateCompanyPersona, listKBDocuments, type PreCallContext, type BotConfig, type LeadBrief, type CompanyEntry } from '../api'

const EMPTY_LEAD: LeadBrief = {
  lead_name: '',
  company_name: '',
  role: '',
  industry: '',
  use_case: '',
  phone_number: '',
  lead_summary: '',
  engagement_action: '',
  target_persona: '',
  linkedin_url: '',
  photo_url: '',
  system_prompt: '',
}

const SAMPLE_LEAD: LeadBrief = {
  lead_name: 'John Smith',
  company_name: 'HappyCloud',
  role: 'Chief Operating Officer',
  industry: 'Artificial Intelligence & Automation',
  use_case: 'Automating outbound sales lead qualification and follow-up',
  phone_number: '+15550192834',
  lead_summary: 'COO of HappyCloud exploring disaster recovery solutions for their existing cloud solutions and SaaS products',
  engagement_action: 'Visited pricing page and requested product demo',
  target_persona: 'Executive Decision Maker',
  linkedin_url: 'https://www.linkedin.com/in/sarah-connor',
  system_prompt: '',
}

export const ELEVENLABS_VOICES = [
  { id: 'ZUrEGyu8GFMwnHbvLhv2', name: 'Monika Sogam' },
  { id: 'l69wlWTZVIKv0UxMucTn', name: 'Ria Rao' },
  { id: 'UqdRqdQVQU1NCH90658L', name: 'Tara' },
  { id: '7LIHJn2g4SPvZIQniujs', name: 'Ramesh P' },
  { id: 'a9paacvZxTlkONiCPzfC', name: 'Dev Shah' },
  { id: '3Dfn3iRttMKWMoZ2tEFU', name: 'Viraj' },
  { id: 'pzxut4zZz4GImZNlqQ3H', name: 'Raju' },
  { id: 'zFLlkq72ysbq1TWC0Mlx', name: 'Anushri' },
]

const DEFAULT_BOT_CONFIG: BotConfig = {
  agent_name: 'Alex',
  client_company: 'Nimesa',
  value_proposition: '',
  primary_outcome: '',
  pain_points: '',
  case_studies: '',
  cta_type: 'discovery call',
  calendar_link: 'https://cal.com/colca-demo',
  voice_id: 'ZUrEGyu8GFMwnHbvLhv2',
}

const EMPTY_BOT_CONFIG: BotConfig = {
  agent_name: 'Alex',
  client_company: 'Nimesa',
  value_proposition: '',
  primary_outcome: '',
  pain_points: '',
  case_studies: '',
  cta_type: 'discovery call',
  calendar_link: '',
  voice_id: 'ZUrEGyu8GFMwnHbvLhv2',
}


const ALLOWED_BOT_CONFIG_KEYS = [
  'agent_name',
  'client_company',
  'value_proposition',
  'primary_outcome',
  'pain_points',
  'case_studies',
  'cta_type',
  'calendar_link',
  'voice_id',
] as const

function sanitizeBotConfig(raw: any): BotConfig {
  const base: BotConfig = { ...EMPTY_BOT_CONFIG }
  if (!raw || typeof raw !== 'object') return base
  for (const k of ALLOWED_BOT_CONFIG_KEYS) {
    if (k in raw && typeof raw[k] === 'string') {
      base[k] = raw[k]
    }
  }
  base.client_company = 'Nimesa'
  return base
}

const DEFAULT_COMPANIES: CompanyEntry[] = [
  { slug: 'nimesa', display_name: 'Nimesa' },
  { slug: 'colca-ai', display_name: 'Colca AI' },
  { slug: 'happycloud', display_name: 'HappyCloud' },
]

function KBInputWithTooltip({
  id,
  value,
  placeholder,
  tooltipText
}: {
  id?: string
  value: string
  placeholder?: string
  tooltipText: string
}) {
  return (
    <div className="kb-input-tooltip-container">
      <Input
        id={id}
        value={value}
        placeholder={placeholder}
        readOnly
        className="uneditable-kb"
        autoComplete="off"
      />
      <span className="kb-info-cloud-popover">
        <span style={{ fontWeight: 600, color: 'var(--gold, #fcc057)', display: 'block', marginBottom: '3px' }}>
          Extracted Field
        </span>
        {tooltipText}
      </span>
    </div>
  )
}

interface BriefFormProps {
  onStartBrowser: (brief: PreCallContext) => Promise<void>
  onStartCall: (brief: PreCallContext) => Promise<void>
  starting: boolean
  error: string | null
  initialLead?: Partial<LeadBrief> | null
  onCompanyChange?: (company: string) => void
  onBotConfigChange?: (config: BotConfig) => void
  onNavigateToKnowledgeBase?: () => void
}

type TabType = 'manual' | 'linkedin' | 'leadforge'

export default function BriefForm({
  onStartBrowser,
  onStartCall,
  starting,
  error,
  initialLead,
  onCompanyChange,
  onBotConfigChange,
  onNavigateToKnowledgeBase,
}: BriefFormProps) {
  const [activeTab, setActiveTab] = useState<TabType>('manual')
  const [lead, setLead] = useState<LeadBrief>(() => initialLead ? { ...EMPTY_LEAD, ...initialLead } : EMPTY_LEAD)
  const [botConfig, setBotConfig] = useState<BotConfig>(() => {
    try {
      const saved = localStorage.getItem('colcaBotConfig')
      return saved ? sanitizeBotConfig(JSON.parse(saved)) : DEFAULT_BOT_CONFIG
    } catch {
      return DEFAULT_BOT_CONFIG
    }
  })

  // Sync initialLead changes (e.g. from LeadDashboard New Call button)
  useEffect(() => {
    if (initialLead) {
      setLead(prev => ({ ...prev, ...initialLead }))
    }
  }, [initialLead])

  useEffect(() => {
    if (botConfig.client_company) {
      onCompanyChange?.(botConfig.client_company)
    }
    onBotConfigChange?.(botConfig)
  }, [botConfig, onCompanyChange, onBotConfigChange])

  // ── Company autocomplete state ──────────────────────────────────────────────
  const [allCompanies, setAllCompanies] = useState<CompanyEntry[]>(DEFAULT_COMPANIES)
  const [companyDropdown, setCompanyDropdown] = useState<CompanyEntry[]>(DEFAULT_COMPANIES)
  const [showDropdown, setShowDropdown] = useState(false)
  const [loadingPersona, setLoadingPersona] = useState(false)
  const [personaLoaded, setPersonaLoaded] = useState<string | null>(null)  // slug of loaded persona
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const dropdownRef = useRef<HTMLDivElement>(null)

  // Load the full company list once on mount (with fallback to default companies)
  useEffect(() => {
    getCompanies()
      .then(companies => {
        if (companies && companies.length > 0) {
          setAllCompanies(companies)
          setCompanyDropdown(companies)
        } else {
          setAllCompanies(DEFAULT_COMPANIES)
          setCompanyDropdown(DEFAULT_COMPANIES)
        }
      })
      .catch(() => {
        setAllCompanies(DEFAULT_COMPANIES)
        setCompanyDropdown(DEFAULT_COMPANIES)
      })
  }, [])

  // Close dropdown on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setShowDropdown(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  // Fetch latest company persona from S3 on mount to populate generated fields
  useEffect(() => {
    const loadInitialPersona = async () => {
      const company = botConfig.client_company || 'Nimesa'
      try {
        const persona = await getCompany(company)
        if (persona) {
          setBotConfig(prev => ({
            ...prev,
            value_proposition: persona.value_proposition || '',
            primary_outcome: persona.primary_outcome || '',
            pain_points: persona.pain_points || '',
          }))
        }
      } catch (err) {
        console.warn('Initial persona load warning:', err)
      }
    }
    loadInitialPersona()
  }, [])

  // Save bot config to local storage whenever it changes
  useEffect(() => {
    localStorage.setItem('colcaBotConfig', JSON.stringify(botConfig))
  }, [botConfig])

  // Debounced company name filter
  const handleCompanyNameChange = useCallback((value: string) => {
    setBotConfig(c => ({ ...c, client_company: value }))

    // If the user clears the field or diverges from the loaded persona, reset loaded marker
    if (personaLoaded && value !== personaLoaded) {
      setPersonaLoaded(null)
    }

    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      const trimmed = value.trim().toLowerCase()
      const source = allCompanies.length > 0 ? allCompanies : DEFAULT_COMPANIES
      if (trimmed.length === 0) {
        setCompanyDropdown(source)
        setShowDropdown(true)
        return
      }
      const filtered = source.filter(c =>
        c.display_name.toLowerCase().includes(trimmed) ||
        c.slug.includes(trimmed.replace(/\s+/g, '-'))
      )
      setCompanyDropdown(filtered.length > 0 ? filtered : source)
      setShowDropdown(true)
    }, 150)
  }, [allCompanies, personaLoaded])

  const handleSelectCompany = useCallback(async (entry: CompanyEntry) => {
    setShowDropdown(false)
    setBotConfig(c => ({ ...c, client_company: entry.display_name }))
    setLoadingPersona(true)
    try {
      const persona = await getCompany(entry.display_name)
      if (persona) {
        setBotConfig({
          ...EMPTY_BOT_CONFIG,
          ...sanitizeBotConfig(persona),
          client_company: entry.display_name, // always keep the display name canonical
        })
        setPersonaLoaded(entry.display_name)
      } else {
        setBotConfig({ ...EMPTY_BOT_CONFIG, client_company: entry.display_name })
        setPersonaLoaded(null)
      }
    } catch (err) {
      console.warn('Failed to fetch company persona:', err)
      setBotConfig({ ...EMPTY_BOT_CONFIG, client_company: entry.display_name })
      setPersonaLoaded(null)
    } finally {
      setLoadingPersona(false)
    }
  }, [])

  const [savingPersona, setSavingPersona] = useState(false)
  const [generatingPersona, setGeneratingPersona] = useState(false)
  const [personaFeedback, setPersonaFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null)

  const showFeedback = (type: 'success' | 'error', message: string) => {
    setPersonaFeedback({ type, message })
    setTimeout(() => {
      setPersonaFeedback(prev => (prev?.message === message ? null : prev))
    }, 4500)
  }

  // Persona handlers kept for programmatic API calls
  const handleAutoGenerate = async () => {
    if (!botConfig.client_company.trim()) return
    setGeneratingPersona(true)
    try {
      const generated = await generateCompanyPersona(botConfig.client_company)
      setBotConfig(prev => ({ ...prev, ...generated }))
      showFeedback('success', ' Persona auto-generated from knowledge base!')
    } catch (err) {
      showFeedback('error', ' Failed to auto-generate persona.')
    } finally {
      setGeneratingPersona(false)
    }
  }

  const handleSavePersona = async () => {
    if (!botConfig.client_company.trim()) return
    setSavingPersona(true)
    try {
      await saveCompanyPersona(botConfig.client_company, botConfig)
      setPersonaLoaded(botConfig.client_company)
      showFeedback('success', ` Persona saved for "${botConfig.client_company}"!`)
    } catch (err) {
      showFeedback('error', ' Failed to save persona.')
    } finally {
      setSavingPersona(false)
    }
  }

  // Prevent TS unused local warnings
  void [savingPersona, generatingPersona, handleAutoGenerate, handleSavePersona, companyDropdown, showDropdown, handleSelectCompany, loadingPersona]

  // ── Knowledge Base Document Count State ───────────────────────────────────
  const [kbDocuments, setKbDocuments] = useState<Array<{ filename: string; size_bytes: number; last_modified: string }>>([])

  const refreshDocuments = useCallback(async () => {
    try {
      const res = await listKBDocuments(botConfig.client_company || 'Nimesa')
      setKbDocuments(res.documents || [])
    } catch {
      setKbDocuments([])
    }
  }, [botConfig.client_company])

  useEffect(() => {
    refreshDocuments()
  }, [refreshDocuments])

  // ── Standard form handlers ──────────────────────────────────────────────────
  const [linkedinUrl, setLinkedinUrl] = useState('')
  const [enriching, setEnriching] = useState(false)
  const [leadForgeFilters, setLeadForgeFilters] = useState({ companyNames: '', leadJobTitles: '' })
  const [leadForgeResults, setLeadForgeResults] = useState<any[]>([])

  const handleLeadChange = (field: keyof LeadBrief) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    setLead(l => ({ ...l, [field]: e.target.value }))
  }

  const handleConfigChange = (field: keyof BotConfig) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
    if (field === 'client_company') {
      handleCompanyNameChange(e.target.value)
    } else {
      setBotConfig(c => ({ ...c, [field]: e.target.value }))
    }
  }

  const handleLinkedInLookup = async () => {
    if (!linkedinUrl) return
    setEnriching(true)
    try {
      const res = await lookupLinkedIn(linkedinUrl)
      if (res.lead) {
        setLead(prev => ({
          ...prev,
          ...res.lead,
          linkedin_url: linkedinUrl,
        }))
        setActiveTab('manual')
      }
    } catch (err) {
      alert("LinkedIn lookup failed.")
    } finally {
      setEnriching(false)
    }
  }

  const handleLeadForgeSearch = async () => {
    if (!leadForgeFilters.companyNames.trim()) return
    setEnriching(true)
    try {
      const filters: any = {}
      const companies = leadForgeFilters.companyNames.split(',').map((s: string) => s.trim()).filter(Boolean)
      const titles = leadForgeFilters.leadJobTitles.split(',').map((s: string) => s.trim()).filter(Boolean)
      if (companies.length > 0) filters.companyNames = { "includes": companies }
      if (titles.length > 0) filters.leadJobTitles = { "includes": titles }
      const res = await searchLeadForge(filters)
      if (res.leads) {
        setLeadForgeResults(res.leads)
      }
    } catch (err) {
      alert("LeadForge search failed.")
    } finally {
      setEnriching(false)
    }
  }

  const selectLeadForgeResult = (result: any) => {
    setLead(prev => ({
      ...prev,
      ...result,
      lead_name: result.lead_name || prev.lead_name,
      company_name: result.company_name || prev.company_name,
      role: result.role || prev.role,
      phone_number: result.phone_number || prev.phone_number,
      linkedin_url: result.linkedin_url || prev.linkedin_url,
      lead_summary: result.lead_summary || prev.lead_summary,
    }))
    setActiveTab('manual')
    setLeadForgeResults([])
  }

  const handleAutofillSample = () => {
    setLead(SAMPLE_LEAD)
    setActiveTab('manual')
  }

  const handleClearLead = () => {
    setLead(EMPTY_LEAD)
    setLinkedinUrl('')
    setLeadForgeResults([])
  }

  const buildPayload = (): PreCallContext => {
    const cleanBot = sanitizeBotConfig(botConfig)
    return {
      ...cleanBot,
      ...lead,
      lead_name: lead.lead_name.trim(),
      company_name: lead.company_name.trim(),
      client_company: cleanBot.client_company.trim(),
    }
  }

  const canStart = lead.lead_name.trim() !== '' && lead.company_name.trim() !== ''
  const canCall = canStart && lead.phone_number.trim() !== ''
  void canCall
  const payload: PreCallContext = buildPayload()

  return (
    <div className="brief-view">
      <span className="brief-eyebrow">Brief & Persona</span>
      <h1 className="brief-heading">Configure Your Outbound Agent</h1>

      {error && (
        <div className="brief-error-banner">
          <div className="brief-error-icon">⚠️</div>
          <div className="brief-error-content">
            <strong>Unable to Start Voice Call</strong>
            <div>{error}</div>
            <span className="brief-error-hint">
              Troubleshooting: Ensure backend service is running and configured with a valid ElevenLabs / Cartesia API Key.
            </span>
          </div>
        </div>
      )}

      {lead.system_prompt && (
        <div style={{
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
          marginBottom: '16px',
          padding: '10px 14px',
          background: 'rgba(45, 127, 116, 0.15)',
          border: '1px solid rgba(95, 184, 171, 0.35)',
          borderRadius: '8px',
          fontSize: '13px',
          color: '#5fb8ab',
        }}>
          <span style={{ fontWeight: 600 }}>✓ Custom system prompt active</span>
          <span style={{ fontSize: '12px', opacity: 0.8 }}>(Overrides dynamic generation for next call)</span>
          <button
            type="button"
            className="btn-outline"
            style={{ padding: '2px 10px', fontSize: '11px', marginLeft: 'auto' }}
            onClick={() => setLead(prev => ({ ...prev, system_prompt: '' }))}
          >
            Reset to Dynamic
          </button>
        </div>
      )}

      <div className="brief-grid">
        {/* SECTION 1: THE LEAD */}
        <Card className="brief-card">
          <CardContent>
            <div className="brief-card-header">
              <h2 className="brief-card-title">1. The Lead</h2>
              <div className="brief-card-actions">
                <button
                  type="button"
                  className="brief-btn-pill accent"
                  onClick={handleAutofillSample}
                  title="Autofill realistic sample lead for testing"
                >
                  Autofill Sample
                </button>
                <button
                  type="button"
                  className="brief-btn-pill"
                  onClick={handleClearLead}
                  title="Clear all lead fields"
                >
                  Clear
                </button>
              </div>
            </div>
            <p className="brief-section-subtitle">
              Prospect profile and prior engagement context.
            </p>

            <div className="brief-tabs">
              <button className={`brief-tab-btn ${activeTab === 'manual' ? 'active' : ''}`} onClick={() => setActiveTab('manual')}>Manual</button>
              <button className={`brief-tab-btn ${activeTab === 'linkedin' ? 'active' : ''}`} onClick={() => setActiveTab('linkedin')}>Scrapin.io</button>
              <button className={`brief-tab-btn ${activeTab === 'leadforge' ? 'active' : ''}`} onClick={() => setActiveTab('leadforge')}>LeadForge</button>
            </div>

            {activeTab === 'linkedin' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div className="brief-field">
                  <label>LinkedIn Profile URL <span className="brief-field-hint">(Fetches full profile & generates LLM brief)</span></label>
                  <Input placeholder="https://www.linkedin.com/in/username" value={linkedinUrl} onChange={e => setLinkedinUrl(e.target.value)} />
                </div>
                <button className="btn-primary" onClick={handleLinkedInLookup} disabled={enriching}>
                  {enriching ? 'Looking up...' : 'Enrich & Auto-Populate'}
                </button>
              </div>
            )}

            {activeTab === 'leadforge' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div className="brief-field">
                  <label>Company Filter <span className="brief-field-hint">(Comma-separated)</span></label>
                  <Input placeholder="e.g. GrowthCorp, Nexus Solutions" value={leadForgeFilters.companyNames} onChange={e => setLeadForgeFilters({ ...leadForgeFilters, companyNames: e.target.value })} />
                </div>
                <div className="brief-field">
                  <label>Job Titles Filter <span className="brief-field-hint">(Comma-separated)</span></label>
                  <Input placeholder="e.g. VP Sales, Chief Revenue Officer" value={leadForgeFilters.leadJobTitles} onChange={e => setLeadForgeFilters({ ...leadForgeFilters, leadJobTitles: e.target.value })} />
                </div>
                <button className="btn-primary" onClick={handleLeadForgeSearch} disabled={enriching}>
                  {enriching ? 'Searching...' : 'Search Leads'}
                </button>
                {leadForgeResults.length > 0 && (
                  <div style={{ maxHeight: '200px', overflowY: 'auto', border: '1px solid var(--border)', borderRadius: '6px', background: 'var(--surface-2)' }}>
                    {leadForgeResults.map((res, i) => (
                      <div key={i} style={{ padding: '8px 12px', borderBottom: '1px solid var(--border)', cursor: 'pointer', fontSize: '12px' }} onClick={() => selectLeadForgeResult(res)}>
                        <strong style={{ color: 'var(--text)' }}>{res.lead_name}</strong> - <span style={{ color: 'var(--text-2)' }}>{res.role} @ {res.company_name}</span>
                        {res.phone_number && <span style={{ marginLeft: 8, color: '#5fb8ab', fontSize: '11px' }}>({res.phone_number})</span>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {activeTab === 'manual' && (
              <div className="brief-group">
                {lead.photo_url && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: 6 }}>
                    <img src={lead.photo_url} alt="Profile" style={{ width: 44, height: 44, borderRadius: '50%', objectFit: 'cover', border: '1px solid var(--border)' }} />
                    <span style={{ fontSize: '12px', color: 'var(--text-2)' }}>Photo retrieved from profile</span>
                  </div>
                )}
                <div className="brief-row">
                  <div className="brief-field">
                    <label>Lead Name <span className="brief-field-hint">(Prospect's full name)</span></label>
                    <Input value={lead.lead_name} onChange={handleLeadChange('lead_name')} placeholder="e.g. Sarah Connor" />
                  </div>
                  <div className="brief-field">
                    <label>Prospect Company <span className="brief-field-hint">(Organization name)</span></label>
                    <Input value={lead.company_name} onChange={handleLeadChange('company_name')} placeholder="e.g. Cyberdyne Systems" />
                  </div>
                </div>
                <div className="brief-row">
                  <div className="brief-field">
                    <label>Job Title / Role <span className="brief-field-hint">(Seniority & title)</span></label>
                    <Input value={lead.role} onChange={handleLeadChange('role')} placeholder="e.g. Chief Operating Officer" />
                  </div>
                  <div className="brief-field">
                    <label>Phone Number <span className="brief-field-hint">(Phone number of the lead)</span></label>
                    <Input value={lead.phone_number} onChange={handleLeadChange('phone_number')} placeholder="e.g. 9876543210" />
                  </div>
                </div>
                <div className="brief-row">
                  <div className="brief-field">
                    <label>Industry <span className="brief-field-hint">(Sector terminology)</span></label>
                    <Input value={lead.industry} onChange={handleLeadChange('industry')} placeholder="e.g. AI & Automation, B2B SaaS" />
                  </div>
                  <div className="brief-field">
                    <label>Relevant Use Case <span className="brief-field-hint">(Core problem to solve)</span></label>
                    <Input value={lead.use_case} onChange={handleLeadChange('use_case')} placeholder="e.g. Automating outbound sales" />
                  </div>
                </div>
                <div className="brief-row">
                  <div className="brief-field">
                    <label>Engagement Action <span className="brief-field-hint">(What triggered the call)</span></label>
                    <Input value={lead.engagement_action || ''} onChange={handleLeadChange('engagement_action')} placeholder="e.g. Visited pricing page & requested demo" />
                  </div>
                </div>
                <div className="brief-field">
                  <label>Summary / Pre-call Context <span className="brief-field-hint">(Notes injected into prompt)</span></label>
                  <Textarea value={lead.lead_summary} onChange={handleLeadChange('lead_summary')} rows={2} placeholder="Brief prospect overview or background notes..." />
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* SECTION 2: BOT CONFIG */}
        <Card className="brief-card">
          <CardContent>
            <div className="brief-card-header">
              <h2 className="brief-card-title">2. Bot Persona</h2>
              <div className="brief-card-actions" style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                {onNavigateToKnowledgeBase && (
                  <button
                    type="button"
                    className="brief-btn-pill accent"
                    onClick={onNavigateToKnowledgeBase}
                    title="Manage company documents in the Knowledge Base tab"
                  >
                    📚 Manage Knowledge Base ({kbDocuments.length} Docs) →
                  </button>
                )}
              </div>
            </div>
            {personaFeedback && (
              <div style={{
                padding: '8px 12px',
                borderRadius: '6px',
                fontSize: '12px',
                marginTop: '8px',
                marginBottom: '12px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                background: personaFeedback.type === 'success' ? 'rgba(74, 222, 128, 0.12)' : 'rgba(239, 68, 68, 0.12)',
                color: personaFeedback.type === 'success' ? '#4ade80' : '#f87171',
                border: `1px solid ${personaFeedback.type === 'success' ? 'rgba(74, 222, 128, 0.25)' : 'rgba(239, 68, 68, 0.25)'}`
              }}>
                <span>{personaFeedback.message}</span>
                <button
                  onClick={() => setPersonaFeedback(null)}
                  style={{ background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', fontSize: '13px', padding: '0 4px', opacity: 0.8 }}
                >
                  ✕
                </button>
              </div>
            )}
            <p className="brief-section-subtitle">
              Define how your agent introduces itself, your company's value proposition, and meeting CTA.
            </p>
            <div className="brief-group">
              <div className="brief-row">
                <div className="brief-field">
                  <label>Agent Name <span className="brief-field-hint">(AI identity)</span></label>
                  <Input value={botConfig.agent_name} onChange={handleConfigChange('agent_name')} placeholder="e.g. Alex" />
                </div>

                <div className="brief-field">
                  <label>Bot Voice <span className="brief-field-hint">(ElevenLabs Voice)</span></label>
                  <select
                    className="brief-select"
                    value={botConfig.voice_id || ELEVENLABS_VOICES[0].id}
                    onChange={handleConfigChange('voice_id')}
                  >
                    {ELEVENLABS_VOICES.map(v => (
                      <option key={v.id} value={v.id}>
                        {v.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Your Company */}
              <div className="brief-field">
                <label>Your Company</label>
                <KBInputWithTooltip
                  id="company-name-input"
                  value={botConfig.client_company || 'Nimesa'}
                  tooltipText="Company profile and persona are bound to the Nimesa knowledge base and cannot be edited."
                />
              </div>

              <div className="brief-field">
                <label>
                  Value Proposition <span className="brief-field-hint">(1-sentence summary of what you do)</span>
                </label>
                <KBInputWithTooltip
                  value={botConfig.value_proposition || ''}
                  placeholder="Upload documents in the knowledge base to auto populate this field"
                  tooltipText="This value proposition is generated from your Knowledge Base documents and cannot be edited manually."
                />
              </div>
              <div className="brief-field">
                <label>
                  Primary Outcome <span className="brief-field-hint">(Main benefit for the prospect)</span>
                </label>
                <KBInputWithTooltip
                  value={botConfig.primary_outcome || ''}
                  placeholder="Upload documents in the knowledge base to auto populate this field"
                  tooltipText="This primary outcome is generated from your Knowledge Base documents and cannot be edited manually."
                />
              </div>
              <div className="brief-field">
                <label>
                  Pain Points Solved <span className="brief-field-hint">(Customer challenges eliminated)</span>
                </label>
                <KBInputWithTooltip
                  value={botConfig.pain_points || ''}
                  placeholder="Upload documents in the knowledge base to auto populate this field"
                  tooltipText="These pain points are generated from your Knowledge Base documents and cannot be edited manually."
                />
              </div>
              <div className="brief-field">
                <label>Case Studies / Social Proof <span className="brief-field-hint">(Customer win metrics)</span></label>
                <Input value={botConfig.case_studies} onChange={handleConfigChange('case_studies')} placeholder="e.g. Helped TechCorp increase qualified meetings by 40%" />
              </div>
              <div className="brief-row">
                <div className="brief-field">
                  <label>Call to Action (CTA) <span className="brief-field-hint">(Meeting goal)</span></label>
                  <Input value={botConfig.cta_type} onChange={handleConfigChange('cta_type')} placeholder="e.g. discovery call, demo walkthrough" />
                </div>
                <div className="brief-field">
                  <label>Booking Link <span className="brief-field-hint">(Optional Cal.com URL)</span></label>
                  <Input value={botConfig.calendar_link} onChange={handleConfigChange('calendar_link')} placeholder="e.g. https://cal.com/colca-demo" />
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      <div style={{ marginTop: '20px', display: 'flex', justifyContent: 'center', gap: '15px' }}>
        <button className="btn-outline" disabled={starting} onClick={() => onStartBrowser(payload)}>
          {starting ? <SpinnerIcon /> : 'Test in browser'}
        </button>
        <button className="btn-primary" disabled={starting} onClick={() => onStartCall(payload)}>
          {starting ? <SpinnerIcon /> : 'Call this number'}
        </button>
      </div>
    </div>
  )
}

function SpinnerIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="3"
      strokeLinecap="round"
      className="spinner-icon"
    >
      <circle cx="12" cy="12" r="10" opacity="0.25" />
      <path d="M12 2a10 10 0 0 1 10 10" />
    </svg>
  )
}