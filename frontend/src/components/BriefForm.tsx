import { useState, useEffect, useRef, useCallback } from 'react'
import { Card, CardContent, Input, Textarea } from '@pipecat-ai/voice-ui-kit'
import { lookupLinkedIn, searchLeadForge, getPromptPreview, getCompanies, getCompany, saveCompanyPersona, generateCompanyPersona, type PreCallContext, type BotConfig, type LeadBrief, type CompanyEntry } from '../api'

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

const DEFAULT_BOT_CONFIG: BotConfig = {
  agent_name: 'Alex',
  client_company: 'Colca AI',
  value_proposition: 'helping B2B teams modernize outbound sales',
  primary_outcome: 'more qualified conversations with less manual work',
  pain_points: 'manual prospecting, slow research, low reply rates',
  case_studies: '',
  cta_type: 'discovery call',
  option_a: 'a time this week',
  option_b: 'early next week',
  calendar_link: '',
}

const EMPTY_BOT_CONFIG: BotConfig = {
  agent_name: 'Alex',
  client_company: '',
  value_proposition: '',
  primary_outcome: '',
  pain_points: '',
  case_studies: '',
  cta_type: 'discovery call',
  option_a: 'a time this week',
  option_b: 'early next week',
  calendar_link: '',
}


interface BriefFormProps {
  onStartBrowser: (brief: PreCallContext) => Promise<void>
  onStartCall: (brief: PreCallContext) => Promise<void>
  starting: boolean
  error: string | null
  initialLead?: Partial<LeadBrief> | null
}

type TabType = 'manual' | 'linkedin' | 'leadforge'

export default function BriefForm({ onStartBrowser, onStartCall, starting, error, initialLead }: BriefFormProps) {
  const [activeTab, setActiveTab] = useState<TabType>('manual')
  const [lead, setLead] = useState<LeadBrief>(() => initialLead ? { ...EMPTY_LEAD, ...initialLead } : EMPTY_LEAD)
  const [botConfig, setBotConfig] = useState<BotConfig>(() => {
    const saved = localStorage.getItem('colcaBotConfig')
    return saved ? JSON.parse(saved) : DEFAULT_BOT_CONFIG
  })

  // ── Company autocomplete state ──────────────────────────────────────────────
  const [allCompanies, setAllCompanies] = useState<CompanyEntry[]>([])
  const [companyDropdown, setCompanyDropdown] = useState<CompanyEntry[]>([])
  const [showDropdown, setShowDropdown] = useState(false)
  const [loadingPersona, setLoadingPersona] = useState(false)
  const [personaLoaded, setPersonaLoaded] = useState<string | null>(null)  // slug of loaded persona
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const dropdownRef = useRef<HTMLDivElement>(null)

  // Load the full company list once on mount
  useEffect(() => {
    getCompanies().then(setAllCompanies).catch(() => {})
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

  // Save bot config to local storage whenever it changes
  useEffect(() => {
    localStorage.setItem('colcaBotConfig', JSON.stringify(botConfig))
  }, [botConfig])

  // Debounced company name filter — 300ms after last keystroke
  const handleCompanyNameChange = useCallback((value: string) => {
    setBotConfig(c => ({ ...c, client_company: value }))

    // If the user clears the field or diverges from the loaded persona, reset loaded marker
    if (personaLoaded && value !== personaLoaded) {
      setPersonaLoaded(null)
    }

    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      const trimmed = value.trim().toLowerCase()
      if (trimmed.length === 0) {
        // Show ALL companies when field is cleared
        setCompanyDropdown(allCompanies)
        setShowDropdown(allCompanies.length > 0)
        return
      }
      const filtered = allCompanies.filter(c =>
        c.display_name.toLowerCase().includes(trimmed) ||
        c.slug.includes(trimmed.replace(/\s+/g, '-'))
      )
      setCompanyDropdown(filtered)
      setShowDropdown(filtered.length > 0)
    }, 300)
  }, [allCompanies, personaLoaded])

  // Load and apply persona when a company is selected from the dropdown
  const handleSelectCompany = useCallback(async (entry: CompanyEntry) => {
    setShowDropdown(false)
    setBotConfig(c => ({ ...c, client_company: entry.display_name }))
    setLoadingPersona(true)
    try {
      const persona = await getCompany(entry.display_name)
      if (persona) {
        setBotConfig({
          ...EMPTY_BOT_CONFIG,
          ...Object.fromEntries(
            Object.entries(persona).filter(([, v]) => v !== undefined && v !== null && v !== '')
          ),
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
  
  const handleAutoGenerate = async () => {
    if (!botConfig.client_company.trim()) return
    setGeneratingPersona(true)
    try {
      const generated = await generateCompanyPersona(botConfig.client_company)
      setBotConfig(prev => ({ ...prev, ...generated }))
      alert("Successfully extracted persona from knowledge base! Review the fields and click Save Persona.")
    } catch (err) {
      alert("Failed to auto-generate persona. Ensure the company has an uploaded knowledge base.")
    } finally {
      setGeneratingPersona(false)
    }
  }

  const handleSavePersona = async () => {
    if (!botConfig.client_company.trim()) return
    setSavingPersona(true)
    try {
      await saveCompanyPersona(botConfig.client_company, botConfig)
      setPersonaLoaded(botConfig.client_company.trim())
      // Refresh the companies list so it appears in the dropdown immediately
      getCompanies().then(setAllCompanies).catch(() => {})
      alert("Bot persona saved successfully!")
    } catch (err) {
      alert("Failed to save bot persona.")
    } finally {
      setSavingPersona(false)
    }
  }

  // ── Standard form handlers ──────────────────────────────────────────────────
  const [linkedinUrl, setLinkedinUrl] = useState('')
  const [enriching, setEnriching] = useState(false)
  const [leadForgeFilters, setLeadForgeFilters] = useState({ companyNames: '', leadJobTitles: '' })
  const [leadForgeResults, setLeadForgeResults] = useState<any[]>([])
  const [showPreview, setShowPreview] = useState(false)
  const [generatingPrompt, setGeneratingPrompt] = useState(false)
  const [previewPrompt, setPreviewPrompt] = useState('')

  const handleLeadChange = (field: keyof LeadBrief) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    setLead(l => ({ ...l, [field]: e.target.value }))
  }

  const handleConfigChange = (field: keyof BotConfig) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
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
    if (!leadForgeFilters.companyNames) return
    setEnriching(true)
    try {
      const filters: any = {}
      if (leadForgeFilters.companyNames) filters.companyNames = { "includes": leadForgeFilters.companyNames.split(',') }
      if (leadForgeFilters.leadJobTitles) filters.leadJobTitles = { "includes": leadForgeFilters.leadJobTitles.split(',') }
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
      lead_name: result.lead_name,
      company_name: result.company_name,
      role: result.role,
      phone_number: result.phone_number,
      linkedin_url: result.linkedin_url,
    }))
    setActiveTab('manual')
    setLeadForgeResults([])
  }

  const handlePreviewPrompt = async () => {
    setGeneratingPrompt(true)
    setShowPreview(true)
    try {
      const res = await getPromptPreview({ ...lead, ...botConfig })
      setPreviewPrompt(res.prompt)
    } catch (err) {
      setPreviewPrompt("Error generating prompt.")
    } finally {
      setGeneratingPrompt(false)
    }
  }

  const applyCustomPrompt = () => {
    setLead(prev => ({ ...prev, system_prompt: previewPrompt }))
    setShowPreview(false)
  }

  const canStart = lead.lead_name.trim() !== '' && lead.company_name.trim() !== ''
  const canCall = canStart && lead.phone_number.trim() !== ''
  const payload: PreCallContext = { ...lead, ...botConfig }

  return (
    <div className="brief-view" style={{ maxWidth: '800px', margin: '0 auto' }}>
      <span className="brief-eyebrow">Brief</span>
      <h1 className="brief-heading">Configure Your Agent</h1>

      {error && <div className="brief-error">{error}</div>}

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '20px' }}>
        {/* SECTION 1: THE LEAD */}
        <Card className="brief-card">
          <CardContent>
            <h2 style={{ marginTop: 0, marginBottom: '15px' }}>1. The Lead</h2>
            
            <div style={{ display: 'flex', gap: '10px', marginBottom: '15px' }}>
              <button className={activeTab === 'manual' ? 'btn-primary' : 'btn-outline'} onClick={() => setActiveTab('manual')}>Manual</button>
              <button className={activeTab === 'linkedin' ? 'btn-primary' : 'btn-outline'} onClick={() => setActiveTab('linkedin')}>Scrapin.io</button>
              <button className={activeTab === 'leadforge' ? 'btn-primary' : 'btn-outline'} onClick={() => setActiveTab('leadforge')}>LeadForge</button>
            </div>

            {activeTab === 'linkedin' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <Input placeholder="LinkedIn URL" value={linkedinUrl} onChange={e => setLinkedinUrl(e.target.value)} />
                <button className="btn-primary" onClick={handleLinkedInLookup} disabled={enriching}>
                  {enriching ? 'Looking up...' : 'Enrich Lead'}
                </button>
              </div>
            )}

            {activeTab === 'leadforge' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <Input placeholder="Company Name(s)" value={leadForgeFilters.companyNames} onChange={e => setLeadForgeFilters({...leadForgeFilters, companyNames: e.target.value})} />
                <Input placeholder="Job Title(s)" value={leadForgeFilters.leadJobTitles} onChange={e => setLeadForgeFilters({...leadForgeFilters, leadJobTitles: e.target.value})} />
                <button className="btn-primary" onClick={handleLeadForgeSearch} disabled={enriching}>
                  {enriching ? 'Searching...' : 'Search Leads'}
                </button>
                {leadForgeResults.length > 0 && (
                  <div style={{ maxHeight: '200px', overflowY: 'auto', border: '1px solid #ccc', borderRadius: '4px' }}>
                    {leadForgeResults.map((res, i) => (
                      <div key={i} style={{ padding: '8px', borderBottom: '1px solid #eee', cursor: 'pointer' }} onClick={() => selectLeadForgeResult(res)}>
                        <strong>{res.lead_name}</strong> - {res.role} @ {res.company_name}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {activeTab === 'manual' && (
              <div className="brief-group">
                {lead.photo_url && <img src={lead.photo_url} alt="Profile" style={{ width: 60, borderRadius: '50%', marginBottom: 10 }} />}
                <div className="brief-row">
                  <div className="brief-field"><label>Lead Name</label><Input value={lead.lead_name} onChange={handleLeadChange('lead_name')} /></div>
                  <div className="brief-field"><label>Company</label><Input value={lead.company_name} onChange={handleLeadChange('company_name')} /></div>
                </div>
                <div className="brief-row">
                  <div className="brief-field"><label>Role</label><Input value={lead.role} onChange={handleLeadChange('role')} /></div>
                  <div className="brief-field"><label>Phone</label><Input value={lead.phone_number} onChange={handleLeadChange('phone_number')} /></div>
                </div>
                <div className="brief-row">
                  <div className="brief-field"><label>Engagement Action (e.g. booked demo)</label><Input value={lead.engagement_action || ''} onChange={handleLeadChange('engagement_action')} /></div>
                </div>
                <div className="brief-field"><label>Summary</label><Textarea value={lead.lead_summary} onChange={handleLeadChange('lead_summary')} rows={2} /></div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* SECTION 2: BOT CONFIG */}
        <Card className="brief-card">
          <CardContent>
            <h2 style={{ marginTop: 0, marginBottom: '15px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              2. Bot Persona
              <div style={{ display: 'flex', gap: '8px' }}>
                <button 
                  className="btn-outline" 
                  style={{ padding: '4px 12px', fontSize: '13px' }} 
                  disabled={!botConfig.client_company.trim() || generatingPersona || savingPersona}
                  onClick={handleAutoGenerate}
                >
                  {generatingPersona ? 'Generating...' : 'Auto-Generate'}
                </button>
                <button 
                  className="btn-primary" 
                  style={{ padding: '4px 12px', fontSize: '13px' }} 
                  disabled={!botConfig.client_company.trim() || savingPersona}
                  onClick={handleSavePersona}
                >
                  {savingPersona ? 'Saving...' : 'Save Persona'}
                </button>
              </div>
            </h2>
            <div className="brief-group">
              <div className="brief-row">
                <div className="brief-field"><label>Agent Name</label><Input value={botConfig.agent_name} onChange={handleConfigChange('agent_name')} /></div>

                {/* Your Company — with autocomplete dropdown */}
                <div className="brief-field" style={{ position: 'relative' }} ref={dropdownRef}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    Your Company
                    {loadingPersona && <span style={{ fontSize: '11px', color: '#888' }}>loading…</span>}
                    {personaLoaded && !loadingPersona && (
                      <span style={{ fontSize: '11px', color: '#4ade80' }}>✓ persona loaded</span>
                    )}
                  </label>
                  <Input
                    id="company-name-input"
                    value={botConfig.client_company}
                    onChange={e => handleCompanyNameChange(e.target.value)}
                    onFocus={() => {
                      // Show all companies on focus (or filtered list if already typed)
                      const trimmed = botConfig.client_company.trim().toLowerCase()
                      const list = trimmed.length === 0
                        ? allCompanies
                        : allCompanies.filter(c =>
                            c.display_name.toLowerCase().includes(trimmed) ||
                            c.slug.includes(trimmed.replace(/\s+/g, '-'))
                          )
                      setCompanyDropdown(list)
                      setShowDropdown(list.length > 0)
                    }}
                    placeholder="Type to search companies…"
                    autoComplete="off"
                  />
                  {/* Show a hint when no companies are registered in S3 yet */}
                  {showDropdown === false && allCompanies.length === 0 && botConfig.client_company.length > 0 && (
                    <div style={{ fontSize: '11px', color: '#f59e0b', marginTop: '4px' }}>
                      ⚠ No companies in S3 yet. Run: <code style={{ fontSize: '10px' }}>python scripts/migrate_local_faiss_to_s3.py</code>
                    </div>
                  )}
                  {showDropdown && companyDropdown.length > 0 && (
                    <div style={{
                      position: 'absolute',
                      top: '100%',
                      left: 0,
                      right: 0,
                      zIndex: 1000,
                      background: 'var(--surface, #1e1e2e)',
                      border: '1px solid var(--border, #333)',
                      borderRadius: '6px',
                      boxShadow: '0 4px 16px rgba(0,0,0,0.4)',
                      maxHeight: '180px',
                      overflowY: 'auto',
                    }}>
                      {companyDropdown.map(entry => (
                        <div
                          key={entry.slug}
                          onClick={() => handleSelectCompany(entry)}
                          style={{
                            padding: '8px 12px',
                            cursor: 'pointer',
                            borderBottom: '1px solid var(--border, #333)',
                            fontSize: '13px',
                          }}
                          onMouseEnter={e => (e.currentTarget.style.background = 'var(--surface-hover, #2a2a3e)')}
                          onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
                        >
                          <span style={{ fontWeight: 600 }}>{entry.display_name}</span>
                          <span style={{ marginLeft: 8, opacity: 0.5, fontSize: '11px' }}>{entry.slug}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
              <div className="brief-field"><label>Value Proposition</label><Input value={botConfig.value_proposition} onChange={handleConfigChange('value_proposition')} /></div>
              <div className="brief-field"><label>Primary Outcome</label><Input value={botConfig.primary_outcome} onChange={handleConfigChange('primary_outcome')} /></div>
              <div className="brief-field"><label>Pain Points</label><Input value={botConfig.pain_points} onChange={handleConfigChange('pain_points')} /></div>
              <div className="brief-row">
                <div className="brief-field"><label>CTA Type</label><Input value={botConfig.cta_type} onChange={handleConfigChange('cta_type')} /></div>
                <div className="brief-field"><label>Booking Link (Optional)</label><Input value={botConfig.calendar_link} onChange={handleConfigChange('calendar_link')} /></div>
              </div>
              <div className="brief-row">
                <div className="brief-field"><label>Option A (Time)</label><Input value={botConfig.option_a} onChange={handleConfigChange('option_a')} /></div>
                <div className="brief-field"><label>Option B (Time)</label><Input value={botConfig.option_b} onChange={handleConfigChange('option_b')} /></div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      <div style={{ marginTop: '20px', display: 'flex', justifyContent: 'center', gap: '15px' }}>
        <button className="btn-outline" onClick={handlePreviewPrompt} disabled={!canStart || starting}>
          {generatingPrompt ? 'Generating...' : 'Preview & Edit Persona Prompt'}
        </button>
        <button className="btn-outline" disabled={!canStart || starting} onClick={() => onStartBrowser(payload)}>
          {starting ? <SpinnerIcon /> : 'Test in browser'}
        </button>
        <button className="btn-primary" disabled={!canCall || starting} onClick={() => onStartCall(payload)}>
          {starting ? <SpinnerIcon /> : 'Call this number'}
        </button>
      </div>

      {showPreview && (
        <div style={{ marginTop: '20px' }}>
          <Card className="brief-card">
            <CardContent>
              <h3 style={{ marginTop: 0 }}>Generated Bot Persona Prompt</h3>
              <p style={{ fontSize: '12px', color: '#666' }}>This AI-generated persona prompt will be injected into the agent's instructions. Edit if needed.</p>
              <Textarea 
                value={previewPrompt} 
                onChange={(e) => setPreviewPrompt(e.target.value)} 
                rows={12} 
                style={{ width: '100%', marginBottom: '10px', fontFamily: 'monospace', fontSize: '13px' }} 
              />
              <div style={{ display: 'flex', gap: '10px' }}>
                <button className="btn-primary" onClick={applyCustomPrompt}>Apply & Close</button>
                <button className="btn-outline" onClick={() => setShowPreview(false)}>Cancel</button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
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