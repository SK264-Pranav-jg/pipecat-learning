import React, { useState, useRef, useMemo, useEffect } from 'react'
import { Input } from '@pipecat-ai/voice-ui-kit'
import { uploadCampaignCSV, type BotConfig } from '../api'

interface CampaignUploadModalProps {
  isOpen: boolean
  onClose: () => void
  onCreated: (campaignId: string) => void
  tenantId: string
  botConfig: BotConfig
}

interface ParsedPreviewRow {
  name: string
  phone: string
  email?: string
  company: string
  role: string
  industry?: string
  engagement_action?: string
  use_case: string
}

export default function CampaignUploadModal({
  isOpen,
  onClose,
  onCreated,
  tenantId,
  botConfig,
}: CampaignUploadModalProps) {
  // Read current active bot config (respecting any edits made in BriefForm or stored in localStorage)
  const activeConfig = useMemo(() => {
    try {
      const saved = localStorage.getItem('colcaBotConfig')
      if (saved) {
        const parsed = JSON.parse(saved)
        return { ...botConfig, ...parsed }
      }
    } catch { }
    return botConfig
  }, [botConfig, isOpen])

  const [campaignName, setCampaignName] = useState('')
  const [agentName, setAgentName] = useState(() => activeConfig.agent_name || 'Alex')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewRows, setPreviewRows] = useState<ParsedPreviewRow[]>([])
  const [totalRows, setTotalRows] = useState<number>(0)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Lock background scroll when modal is open
  useEffect(() => {
    if (isOpen) {
      const originalOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
      return () => {
        document.body.style.overflow = originalOverflow
      }
    }
  }, [isOpen])

  useEffect(() => {
    if (isOpen) {
      setAgentName(activeConfig.agent_name || 'Alex')
    }
  }, [isOpen, activeConfig])

  if (!isOpen) return null

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    processFile(file)
  }

  const processFile = (file: File) => {
    setSelectedFile(file)
    setError(null)

    if (!campaignName) {
      const baseName = file.name.replace(/\.[^/.]+$/, '').replace(/[-_]/g, ' ')
      setCampaignName(`Campaign - ${baseName}`)
    }

    const reader = new FileReader()
    reader.onload = (event) => {
      try {
        const text = event.target?.result as string
        const lines = text.split(/\r\n|\n/).filter(l => l.trim().length > 0)
        if (lines.length <= 1) {
          setError('CSV file appears to be empty or has no data rows.')
          return
        }

        const headers = lines[0].split(',').map(h => h.trim().replace(/^["']|["']$/g, '').toLowerCase().replace(/[\s-_.]/g, ''))
        const rows: ParsedPreviewRow[] = []

        for (let i = 1; i < Math.min(lines.length, 4); i++) {
          const values = parseCSVLine(lines[i])
          const rowObj: Record<string, string> = {}
          headers.forEach((h, idx) => {
            if (idx < values.length) rowObj[h] = values[idx].trim()
          })

          const name = rowObj['leadname'] || rowObj['fullname'] || rowObj['name'] || rowObj['contactname'] ||
            `${rowObj['firstname'] || ''} ${rowObj['lastname'] || ''}`.trim() || `Lead #${i}`
          const phone = rowObj['phonenumber'] || rowObj['phone'] || rowObj['mobile'] || rowObj['mobilenumber'] || rowObj['contact'] || ''
          const email = rowObj['email'] || rowObj['emailaddress'] || rowObj['mail'] || ''
          const company = rowObj['companyname'] || rowObj['company'] || rowObj['organization'] || ''
          const role = rowObj['role'] || rowObj['jobtitle'] || rowObj['title'] || rowObj['designation'] || ''
          const industry = rowObj['industry'] || rowObj['sector'] || rowObj['vertical'] || ''
          const engagement_action = rowObj['engagementaction'] || rowObj['engagement'] || rowObj['action'] || rowObj['trigger'] || ''
          const use_case = rowObj['usecase'] || rowObj['notes'] || rowObj['customnotes'] || rowObj['description'] || ''

          rows.push({ name, phone, email, company, role, industry, engagement_action, use_case })
        }

        setPreviewRows(rows)
        setTotalRows(lines.length - 1)
      } catch (err) {
        setError('Failed to parse CSV preview. File format may be corrupted.')
      }
    }
    reader.readAsText(file)
  }

  const parseCSVLine = (text: string): string[] => {
    const result: string[] = []
    let cur = ''
    let inQuotes = false
    for (let i = 0; i < text.length; i++) {
      const c = text[i]
      if (c === '"') inQuotes = !inQuotes
      else if (c === ',' && !inQuotes) {
        result.push(cur.replace(/^["']|["']$/g, ''))
        cur = ''
      } else {
        cur += c
      }
    }
    result.push(cur.replace(/^["']|["']$/g, ''))
    return result
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedFile) {
      setError('Please select a CSV file to upload.')
      return
    }
    if (!campaignName.trim()) {
      setError('Please provide a campaign name.')
      return
    }

    setUploading(true)
    setError(null)

    const finalBotConfig: BotConfig = {
      ...activeConfig,
      agent_name: agentName.trim() || activeConfig.agent_name || 'Alex',
    }

    try {
      const res = await uploadCampaignCSV(
        selectedFile,
        campaignName.trim(),
        tenantId || finalBotConfig.client_company || 'default',
        finalBotConfig
      )
      onCreated(res.campaign_id)
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create campaign')
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="campaign-modal-backdrop" onClick={onClose}>
      <div className="campaign-modal-card" onClick={e => e.stopPropagation()}>
        <div className="campaign-modal-header">
          <div>
            <span className="brief-eyebrow">Outbound Calling</span>
            <h2 className="campaign-modal-title">Create Outbound Campaign</h2>
          </div>
          <button className="campaign-modal-close" onClick={onClose}>&times;</button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="campaign-modal-body">
            {error && <div className="call-error" style={{ marginBottom: 16 }}>{error}</div>}

            <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr', gap: 12 }}>
              <div className="brief-field">
                <label className="brief-label" htmlFor="camp-name">Campaign Name</label>
                <Input
                  id="camp-name"
                  value={campaignName}
                  onChange={(e) => setCampaignName(e.target.value)}
                  placeholder="e.g. Q3 Security Demo Outreach"
                  required
                />
              </div>

              <div className="brief-field">
                <label className="brief-label" htmlFor="agent-name">Agent Name</label>
                <Input
                  id="agent-name"
                  value={agentName}
                  onChange={(e) => setAgentName(e.target.value)}
                  placeholder="e.g. Alex"
                  required
                />
              </div>
            </div>

            <div className="brief-field">
              <label className="brief-label">Upload CSV File (50–100+ Leads)</label>
              <div
                className="campaign-dropzone"
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault()
                  if (e.dataTransfer.files?.[0]) processFile(e.dataTransfer.files[0])
                }}
              >
                <input
                  type="file"
                  ref={fileInputRef}
                  onChange={handleFileChange}
                  accept=".csv,text/csv"
                  style={{ display: 'none' }}
                />
                <div className="campaign-dropzone-icon">
                  <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                    <polyline points="17 8 12 3 7 8" />
                    <line x1="12" y1="3" x2="12" y2="15" />
                  </svg>
                </div>
                {selectedFile ? (
                  <div>
                    <span className="campaign-dropzone-name">{selectedFile.name}</span>
                    <span className="campaign-dropzone-sub">{totalRows} contact leads detected</span>
                  </div>
                ) : (
                  <div>
                    <span className="campaign-dropzone-text">Click or drag & drop contact CSV here</span>
                    <span className="campaign-dropzone-sub">Accepts: Name, Phone / Mobile, Email, Company, Role, Engagement Action, Industry, Notes / Pain Points</span>
                  </div>
                )}
              </div>
            </div>

            {previewRows.length > 0 && (
              <div className="campaign-preview-section">
                <div className="campaign-preview-header">
                  <span>Lead Preview (First {previewRows.length} of {totalRows} contacts)</span>
                </div>
                <div className="campaign-preview-table-wrap">
                  <table className="campaign-preview-table">
                    <thead>
                      <tr>
                        <th>Lead Name</th>
                        <th>Contact</th>
                        <th>Company & Role</th>
                        <th>Engagement / Trigger</th>
                      </tr>
                    </thead>
                    <tbody>
                      {previewRows.map((r, idx) => (
                        <tr key={idx}>
                          <td><strong>{r.name || '—'}</strong></td>
                          <td>
                            <span style={{ fontFamily: 'monospace', display: 'block' }}>{r.phone || '—'}</span>
                            {r.email && <small style={{ display: 'block', color: 'var(--text-3)' }}>{r.email}</small>}
                          </td>
                          <td>
                            <span>{r.company || '—'}</span>
                            {r.role && <small style={{ display: 'block', color: 'var(--text-3)' }}>{r.role}</small>}
                          </td>
                          <td>
                            <span style={{ fontSize: 11.5, color: 'var(--teal-mid, #5fb8ab)' }}>
                              {r.engagement_action || r.use_case || '—'}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="campaign-config-summary">
              <span className="campaign-config-summary-label">Target Bot Configuration:</span>
              <div className="campaign-config-summary-badge">
                <span><strong>Company:</strong> {activeConfig.client_company || 'Nimesa'}</span>
                <span>·</span>
                <span><strong>Agent:</strong> {agentName || activeConfig.agent_name || 'Alex'}</span>
                <span>·</span>
                <span><strong>CTA:</strong> {activeConfig.cta_type || 'discovery call'}</span>
              </div>
            </div>
          </div>

          <div className="campaign-modal-footer">
            <button type="button" className="btn-outline" onClick={onClose} disabled={uploading}>
              Cancel
            </button>
            <button
              type="submit"
              className="btn-start"
              disabled={uploading || !selectedFile || !campaignName.trim()}
            >
              {uploading ? 'Processing CSV…' : 'Create & Open Campaign'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
