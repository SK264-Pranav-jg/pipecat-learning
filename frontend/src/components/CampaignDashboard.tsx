import React, { useState, useEffect, useMemo, useCallback } from 'react'
import { Card, CardContent } from '@pipecat-ai/voice-ui-kit'
import {
  getCampaign,
  listCampaigns,
  startCampaign,
  pauseCampaign,
  resumeCampaign,
  stopCampaign,
  deleteCampaign,
  getCampaignExportUrl,
  subscribeToCampaignEvents,
  hangupVobizCall,
  type Campaign,
  type CampaignEvent,
  type ActiveCallInfo,
  type BotConfig,
} from '../api'
import { dispositionStyle, sentimentStyle } from '../disposition'
import CampaignUploadModal from './CampaignUploadModal'

interface CampaignDashboardProps {
  tenantId: string
  botConfig: BotConfig
  initialCampaignId?: string | null
  onOpenSingleCall?: () => void
}

export default function CampaignDashboard({
  tenantId,
  botConfig,
  initialCampaignId,
}: CampaignDashboardProps) {
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [activeCampaignId, setActiveCampaignId] = useState<string | null>(() => {
    if (initialCampaignId) return initialCampaignId
    try {
      return localStorage.getItem('colcaActiveCampaignId') || null
    } catch {
      return null
    }
  })
  const [campaign, setCampaign] = useState<Campaign | null>(null)
  const [activeCalls, setActiveCalls] = useState<ActiveCallInfo[]>([])
  const [concurrencyLimit] = useState<number>(3)
  const [nowTimestamp, setNowTimestamp] = useState<number>(Date.now())
  const [loading, setLoading] = useState(false)
  const [actionLoading, setActionLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [uploadModalOpen, setUploadModalOpen] = useState(false)

  // Persist selected campaign ID
  useEffect(() => {
    if (activeCampaignId) {
      try {
        localStorage.setItem('colcaActiveCampaignId', activeCampaignId)
      } catch { }
    }
  }, [activeCampaignId])

  // Live timer tick for all concurrent channels
  useEffect(() => {
    const timer = setInterval(() => setNowTimestamp(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])

  // Table filtering & search
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [expandedLeadId, setExpandedLeadId] = useState<string | null>(null)

  // Fetch tenant campaigns list
  const fetchCampaignsList = useCallback(async () => {
    try {
      const list = await listCampaigns(tenantId)
      setCampaigns(list)
      if (list.length > 0) {
        const saved = localStorage.getItem('colcaActiveCampaignId')
        const exists = saved && list.some(c => c.id === saved)
        if (exists) {
          setActiveCampaignId(saved)
        } else if (!activeCampaignId) {
          setActiveCampaignId(list[0].id)
        }
      }
    } catch (err) {
      console.error('Failed to load campaigns list:', err)
    }
  }, [tenantId, activeCampaignId])

  useEffect(() => {
    fetchCampaignsList()
  }, [fetchCampaignsList])

  // Fetch active campaign details
  const fetchActiveCampaign = useCallback(async (campId: string) => {
    setLoading(true)
    setError(null)
    try {
      const data = await getCampaign(campId, tenantId)
      setCampaign(data)
      if (data.active_calls) {
        setActiveCalls(data.active_calls)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch campaign details')
    } finally {
      setLoading(false)
    }
  }, [tenantId])

  useEffect(() => {
    if (activeCampaignId) {
      fetchActiveCampaign(activeCampaignId)
    } else {
      setCampaign(null)
      setActiveCalls([])
    }
  }, [activeCampaignId, fetchActiveCampaign])

  // Real-time SSE Subscription for live campaign progress & concurrent line updates
  useEffect(() => {
    if (!activeCampaignId) return

    const unsubscribe = subscribeToCampaignEvents(activeCampaignId, (event: CampaignEvent) => {
      if (event.type === 'ACTIVE_CALLS_UPDATED' && event.active_calls !== undefined) {
        setActiveCalls(event.active_calls)
      }

      if (event.type === 'LEAD_STATUS_CHANGED') {
        const finishedStatuses = ['completed', 'no_answer', 'failed', 'interrupted', 'cancelled', 'booked']
        if (event.lead_id && finishedStatuses.includes(event.call_status as string)) {
          setActiveCalls(prev => prev.filter(c => c.lead_id !== event.lead_id && c.call_id !== event.call_id))
        }
      }

      setCampaign(prev => {
        if (!prev || prev.id !== event.campaign_id) return prev

        const updated = { ...prev }

        if (event.type === 'CAMPAIGN_STARTED') {
          updated.status = 'running'
          updated.is_running = true
        } else if (event.type === 'CAMPAIGN_PAUSED') {
          updated.status = 'paused'
          updated.is_running = false
        } else if (event.type === 'CAMPAIGN_STOPPED') {
          updated.status = 'cancelled'
          updated.is_running = false
          setActiveCalls([])
        } else if (event.type === 'CAMPAIGN_COMPLETED') {
          updated.status = 'completed'
          updated.is_running = false
          setActiveCalls([])
        }

        if (event.stats) {
          updated.total_leads = event.stats.total
          updated.dialed_leads = event.stats.dialed
          updated.connected_leads = event.stats.connected
          updated.completed_leads = event.stats.completed
          updated.meeting_booked_count = event.stats.meeting_booked
        }

        // Update single lead status in leads list
        if (event.lead_id && updated.leads) {
          updated.leads = updated.leads.map(l => {
            if (l.id === event.lead_id) {
              return {
                ...l,
                call_id: event.call_id || l.call_id,
                call_status: (event.call_status as any) || l.call_status,
                outcome: event.outcome !== undefined ? (event.outcome as any) : l.outcome,
                sentiment: event.sentiment !== undefined ? (event.sentiment as any) : l.sentiment,
                call_duration_secs: event.call_duration_secs !== undefined ? event.call_duration_secs : l.call_duration_secs,
                started_at: event.started_at || l.started_at,
                ended_at: event.ended_at || l.ended_at,
              }
            }
            return l
          })
        }

        return updated
      })

      // Refresh campaigns dropdown counters periodically
      if (event.type === 'CAMPAIGN_COMPLETED' || event.type === 'CAMPAIGN_STOPPED') {
        fetchCampaignsList()
      }
    })

    return () => {
      unsubscribe()
    }
  }, [activeCampaignId, fetchCampaignsList])

  // Actions
  const handleStart = async () => {
    if (!activeCampaignId) return
    setActionLoading(true)
    setError(null)
    try {
      await startCampaign(activeCampaignId, concurrencyLimit)
      setCampaign(prev => prev ? { ...prev, status: 'running', is_running: true } : null)
      fetchCampaignsList()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start campaign')
    } finally {
      setActionLoading(false)
    }
  }

  const handlePause = async () => {
    if (!activeCampaignId) return
    setActionLoading(true)
    try {
      await pauseCampaign(activeCampaignId)
      setCampaign(prev => prev ? { ...prev, status: 'paused', is_running: false } : null)
      fetchCampaignsList()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to pause campaign')
    } finally {
      setActionLoading(false)
    }
  }

  const handleResume = async () => {
    if (!activeCampaignId) return
    setActionLoading(true)
    try {
      await resumeCampaign(activeCampaignId, concurrencyLimit)
      setCampaign(prev => prev ? { ...prev, status: 'running', is_running: true } : null)
      fetchCampaignsList()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to resume campaign')
    } finally {
      setActionLoading(false)
    }
  }

  const handleHangupSingleCall = async (callId: string) => {
    try {
      await hangupVobizCall(callId)
      setActiveCalls(prev => prev.filter(c => c.call_id !== callId))
    } catch (err) {
      console.error('Failed to hang up line:', err)
    }
  }

  const handleStopAllCalls = async () => {
    if (!activeCampaignId) return
    if (!confirm('⚠️ Are you sure you want to stop the campaign and END ALL ONGOING CALLS immediately?')) {
      return
    }
    setActionLoading(true)
    try {
      await stopCampaign(activeCampaignId)
      setCampaign(prev => prev ? { ...prev, status: 'cancelled', is_running: false } : null)
      fetchCampaignsList()
      fetchActiveCampaign(activeCampaignId)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to stop all calls')
    } finally {
      setActionLoading(false)
    }
  }

  const handleDeleteCampaign = async () => {
    if (!activeCampaignId || !campaign) return
    if (!confirm(`Delete campaign "${campaign.name}" and all associated records?`)) return

    setActionLoading(true)
    try {
      await deleteCampaign(activeCampaignId, tenantId)
      setActiveCampaignId(null)
      setCampaign(null)
      fetchCampaignsList()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete campaign')
    } finally {
      setActionLoading(false)
    }
  }

  // Filtered leads list
  const filteredLeads = useMemo(() => {
    if (!campaign?.leads) return []
    return campaign.leads.filter(lead => {
      // Status Filter
      if (statusFilter === 'completed' && lead.call_status !== 'completed') return false
      if (statusFilter === 'in_progress' && lead.call_status !== 'in_progress' && lead.call_status !== 'dialing' && lead.call_status !== 'summarizing') return false
      if (statusFilter === 'queued' && lead.call_status !== 'queued') return false
      if (statusFilter === 'failed' && lead.call_status !== 'failed' && lead.call_status !== 'no_answer') return false
      if (statusFilter === 'meetings' && lead.outcome !== 'Meeting Booked') return false

      // Search Query
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase()
        const matchName = lead.lead_name.toLowerCase().includes(q)
        const matchPhone = lead.phone_number.toLowerCase().includes(q)
        const matchCompany = (lead.company_name || '').toLowerCase().includes(q)
        const matchRole = (lead.role || '').toLowerCase().includes(q)
        return matchName || matchPhone || matchCompany || matchRole
      }
      return true
    })
  }, [campaign?.leads, statusFilter, searchQuery])

  // Computed KPI metrics
  const totalLeads = campaign?.total_leads || 0
  const dialedCount = campaign?.dialed_leads || 0
  const dialedPct = totalLeads > 0 ? Math.round((dialedCount / totalLeads) * 100) : 0
  const connectedCount = campaign?.connected_leads || 0
  const connectedPct = dialedCount > 0 ? Math.round((connectedCount / dialedCount) * 100) : 0
  const bookedCount = campaign?.meeting_booked_count || 0
  const bookedPct = connectedCount > 0 ? Math.round((bookedCount / connectedCount) * 100) : 0

  const avgDurationFormatted = useMemo(() => {
    if (!campaign?.leads) return '—'
    const completedWithDuration = campaign.leads.filter(l => l.call_duration_secs && l.call_duration_secs > 0)
    if (completedWithDuration.length === 0) return '—'
    const totalSecs = completedWithDuration.reduce((acc, curr) => acc + (curr.call_duration_secs || 0), 0)
    const avgSecs = Math.round(totalSecs / completedWithDuration.length)
    const m = Math.floor(avgSecs / 60)
    const s = avgSecs % 60
    return `${m}m ${s.toString().padStart(2, '0')}s`
  }, [campaign?.leads])

  const formatTimer = (sec: number) => {
    const m = Math.floor(sec / 60)
    const s = sec % 60
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`
  }

  const formatDurationSecs = (sec?: number | null) => {
    if (!sec || sec <= 0) return '—'
    const m = Math.floor(sec / 60)
    const s = sec % 60
    return `${m}m ${s.toString().padStart(2, '0')}s`
  }

  const formatDateTime = (iso?: string | null) => {
    if (!iso) return '—'
    const d = new Date(iso)
    if (isNaN(d.getTime())) return '—'
    return d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  }

  return (
    <div className="campaign-hub">
      {/* Top Header Row */}
      <div className="campaign-hub-header">
        <div className="campaign-hub-title-area">
          <span className="brief-eyebrow">Outbound Calling Campaign</span>
          <div className="campaign-selector-row">
            {campaigns.length > 0 ? (
              <select
                className="campaign-select-dropdown"
                value={activeCampaignId || ''}
                onChange={(e) => setActiveCampaignId(e.target.value)}
              >
                {campaigns.map(c => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.total_leads} leads) — {c.status.toUpperCase()}
                  </option>
                ))}
              </select>
            ) : (
              <h1 className="brief-heading">No Outbound Campaigns Yet</h1>
            )}
            {campaign && (
              <span className={`campaign-status-badge status-${campaign.status}`}>
                <span className="dot" />
                {campaign.status.toUpperCase()}
              </span>
            )}
          </div>
        </div>

        <div className="campaign-hub-actions">
          <button className="btn-outline" onClick={() => setUploadModalOpen(true)}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M12 5v14M5 12h14" />
            </svg>
            New Campaign
          </button>
          {campaign && (
            <a
              href={getCampaignExportUrl(campaign.id, tenantId)}
              download
              className="btn-outline"
              title="Export leads to CSV"
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3" />
              </svg>
              Export CSV
            </a>
          )}
        </div>
      </div>

      {error && <div className="call-error" style={{ marginBottom: 16 }}>{error}</div>}

      {loading && !campaign ? (
        <div className="campaign-empty-view" style={{ padding: '36px 20px' }}>
          <div className="disposition-loading-ring" style={{ width: 32, height: 32, margin: '0 auto 12px auto' }} />
          <p style={{ color: 'var(--text-2)' }}>Loading campaign details…</p>
        </div>
      ) : campaign ? (
        <>
          {/* KPI Stat Cards Grid */}
          <div className="campaign-kpi-grid">
            <div className="campaign-kpi-card">
              <span className="campaign-kpi-label">TOTAL LEADS</span>
              <span className="campaign-kpi-value">{totalLeads}</span>
              <span className="campaign-kpi-sub">Uploaded in queue</span>
            </div>
            <div className="campaign-kpi-card">
              <span className="campaign-kpi-label">DIALED</span>
              <span className="campaign-kpi-value">{dialedCount} <small>({dialedPct}%)</small></span>
              <span className="campaign-kpi-sub">{totalLeads - dialedCount} queued remaining</span>
            </div>
            <div className="campaign-kpi-card">
              <span className="campaign-kpi-label">CONNECTED RATE</span>
              <span className="campaign-kpi-value" style={{ color: 'var(--teal-mid, #5fb8ab)' }}>
                {connectedCount} <small>({connectedPct}%)</small>
              </span>
              <span className="campaign-kpi-sub">Live conversations</span>
            </div>
            <div className="campaign-kpi-card">
              <span className="campaign-kpi-label">MEETINGS BOOKED</span>
              <span className="campaign-kpi-value" style={{ color: 'var(--gold, #fcc057)' }}>
                {bookedCount} <small>({bookedPct}%)</small>
              </span>
              <span className="campaign-kpi-sub">Qualified conversions</span>
            </div>
            <div className="campaign-kpi-card">
              <span className="campaign-kpi-label">AVG TALK TIME</span>
              <span className="campaign-kpi-value">{avgDurationFormatted}</span>
              <span className="campaign-kpi-sub">Per connected call</span>
            </div>
          </div>

          {/* Progress Bar & Campaign Control Buttons */}
          <div className="campaign-controls-bar">
            <div className="campaign-progress-wrap">
              <div className="campaign-progress-info">
                <span>Progress: <strong>{dialedCount} of {totalLeads} calls placed</strong></span>
                <span>{dialedPct}%</span>
              </div>
              <div className="campaign-progress-track">
                <div
                  className={`campaign-progress-fill ${campaign.is_running ? 'running-pulse' : ''}`}
                  style={{ width: `${dialedPct}%` }}
                />
              </div>
            </div>

            <div className="campaign-button-group">
              {campaign.status === 'draft' && (
                <button
                  className="btn-start campaign-btn-primary"
                  onClick={handleStart}
                  disabled={actionLoading || totalLeads === 0}
                >
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
                    <polygon points="5 3 19 12 5 21 5 3" />
                  </svg>
                  Start Campaign (1-Click)
                </button>
              )}

              {campaign.status === 'running' && (
                <button className="btn-outline" onClick={handlePause} disabled={actionLoading}>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                    <rect x="6" y="4" width="4" height="16" />
                    <rect x="14" y="4" width="4" height="16" />
                  </svg>
                  Pause
                </button>
              )}

              {campaign.status === 'paused' && (
                <button className="btn-start campaign-btn-primary" onClick={handleResume} disabled={actionLoading}>
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
                    <polygon points="5 3 19 12 5 21 5 3" />
                  </svg>
                  Resume Dialing
                </button>
              )}

              {(campaign.status === 'running' || campaign.status === 'paused') && (
                <button
                  className="campaign-btn-emergency"
                  onClick={handleStopAllCalls}
                  disabled={actionLoading}
                  title="Hangup ongoing calls and stop remaining queue"
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                    <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
                  </svg>
                  End All Calls / Stop
                </button>
              )}

              <button
                className="btn-outline"
                style={{ color: '#ef4444', borderColor: 'rgba(239, 68, 68, 0.3)' }}
                onClick={handleDeleteCampaign}
                disabled={actionLoading || campaign.is_running}
                title="Delete campaign and all records"
              >
                Delete
              </button>
            </div>
          </div>

          {/* Active Concurrent Calls Multi-Line Grid */}
          {activeCalls.length > 0 && (
            <div className="campaign-active-lines-section">
              <div className="campaign-active-lines-head">
                <div className="campaign-active-pulse">
                  <span className="live-dot" />
                  <span className="pulse-ring" />
                </div>
                <span className="campaign-active-lines-title">
                  LIVE CONCURRENT CHANNELS ({activeCalls.length} of {concurrencyLimit} Lines In-Flight)
                </span>
              </div>
              <div className="campaign-active-lines-grid">
                {activeCalls.map((ac, idx) => {
                  const elapsedSec = Math.max(
                    0,
                    Math.floor((nowTimestamp - new Date(ac.started_at).getTime()) / 1000)
                  )
                  return (
                    <div key={ac.call_id} className="campaign-active-channel-card">
                      <div className="campaign-channel-head">
                        <span className="campaign-channel-tag">CHANNEL #{idx + 1}</span>
                        <span className={`channel-status-pill status-${ac.call_status}`}>
                          <span className="channel-dot" />
                          {ac.call_status === 'in_progress' ? 'CONNECTED' : ac.call_status === 'disconnected' ? 'ENDED' : 'DIALING…'}
                        </span>
                      </div>
                      <div className="campaign-channel-body">
                        <span className="campaign-channel-name">{ac.lead_name}</span>
                        <span className="campaign-channel-sub">
                          {ac.company_name || '—'} {ac.role ? `(${ac.role})` : ''}
                        </span>
                        <span className="campaign-channel-phone">{ac.phone_number}</span>
                      </div>
                      <div className="campaign-channel-footer">
                        <span className="campaign-channel-timer">
                          {ac.call_status === 'in_progress' ? formatTimer(elapsedSec) : ac.call_status === 'disconnected' ? 'Ended' : 'Ringing…'}
                        </span>
                        <button
                          className="campaign-channel-hangup"
                          onClick={() => handleHangupSingleCall(ac.call_id)}
                          title="Hangup this line only"
                        >
                          End Line
                        </button>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* Leads Table & Search Bar */}
          <Card className="campaign-leads-card">
            <CardContent style={{ padding: 0 }}>
              <div className="campaign-leads-toolbar">
                <div className="campaign-search-box">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <circle cx="11" cy="11" r="8" />
                    <line x1="21" y1="21" x2="16.65" y2="16.65" />
                  </svg>
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search leads by name, company, role, or phone…"
                    className="campaign-search-input"
                  />
                  {searchQuery && (
                    <button className="campaign-search-clear" onClick={() => setSearchQuery('')}>&times;</button>
                  )}
                </div>

                <div className="campaign-filter-tabs">
                  {[
                    { id: 'all', label: `All (${campaign.leads?.length || 0})` },
                    { id: 'in_progress', label: 'In Call / Dialing' },
                    { id: 'completed', label: 'Completed' },
                    { id: 'meetings', label: 'Meetings Booked' },
                    { id: 'queued', label: 'Queued' },
                    { id: 'failed', label: 'No Answer / Failed' },
                  ].map(tab => (
                    <button
                      key={tab.id}
                      className={`campaign-filter-tab ${statusFilter === tab.id ? 'active' : ''}`}
                      onClick={() => setStatusFilter(tab.id)}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Table */}
              <div className="campaign-table-container">
                <table className="campaign-leads-table">
                  <thead>
                    <tr>
                      <th style={{ width: 44 }}>#</th>
                      <th>Lead Name</th>
                      <th>Company & Role</th>
                      <th>Phone</th>
                      <th>Status</th>
                      <th>Duration</th>
                      <th>Disposition</th>
                      <th>Sentiment</th>
                      <th style={{ width: 80, textAlign: 'center' }}>Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredLeads.length === 0 ? (
                      <tr>
                        <td colSpan={9} style={{ textAlign: 'center', padding: '36px 0', color: 'var(--text-3)' }}>
                          No leads matching current filters.
                        </td>
                      </tr>
                    ) : (
                      filteredLeads.map((lead) => {
                        const isExpanded = expandedLeadId === lead.id
                        const dStyle = dispositionStyle(lead.outcome)
                        const sStyle = sentimentStyle(lead.sentiment)
                        const isLive = lead.call_status === 'in_progress' || lead.call_status === 'dialing'

                        return (
                          <React.Fragment key={lead.id}>
                            <tr
                              className={`campaign-lead-row ${isLive ? 'row-live' : ''} ${isExpanded ? 'row-expanded' : ''}`}
                              onClick={() => setExpandedLeadId(isExpanded ? null : lead.id)}
                            >
                              <td style={{ color: 'var(--text-3)', fontFamily: 'monospace' }}>
                                {lead.scheduled_order + 1}
                              </td>
                              <td>
                                <span className="campaign-lead-name">{lead.lead_name}</span>
                                {lead.email && <span className="campaign-lead-sub">{lead.email}</span>}
                              </td>
                              <td>
                                <span className="campaign-lead-company">{lead.company_name || '—'}</span>
                                {lead.role && <span className="campaign-lead-sub">{lead.role}</span>}
                              </td>
                              <td style={{ fontFamily: 'monospace' }}>{lead.phone_number}</td>
                              <td>
                                <span className={`lead-status-pill status-pill-${lead.call_status}`}>
                                  <span className="dot" />
                                  {lead.call_status.replace(/_/g, ' ')}
                                </span>
                              </td>
                              <td style={{ fontFamily: 'monospace' }}>
                                {formatDurationSecs(lead.call_duration_secs)}
                              </td>
                              <td>
                                {lead.call_status === 'summarizing' ? (
                                  <span className="disposition-badge lead-badge-compact disposition-badge-pending">
                                    <SmallSpinner />
                                    Generating…
                                  </span>
                                ) : lead.outcome ? (
                                  <span
                                    className="disposition-badge lead-badge-compact"
                                    style={{ color: dStyle.fg, background: dStyle.bg, border: `1px solid ${dStyle.border}` }}
                                  >
                                    <span className="dot" style={{ background: dStyle.dot }} />
                                    {dStyle.label}
                                  </span>
                                ) : (
                                  <span style={{ color: 'var(--text-3)' }}>—</span>
                                )}
                              </td>
                              <td>
                                {lead.sentiment ? (
                                  <span
                                    className="disposition-badge lead-badge-compact"
                                    style={{ color: sStyle.fg, background: sStyle.bg, border: `1px solid ${sStyle.border}` }}
                                  >
                                    {sStyle.arrow} {sStyle.label}
                                  </span>
                                ) : (
                                  <span style={{ color: 'var(--text-3)' }}>—</span>
                                )}
                              </td>
                              <td style={{ textAlign: 'center' }}>
                                <button className="campaign-expand-btn" title="View details & transcript">
                                  <svg
                                    width="14"
                                    height="14"
                                    viewBox="0 0 24 24"
                                    fill="none"
                                    stroke="currentColor"
                                    strokeWidth="2"
                                    style={{ transform: isExpanded ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.2s' }}
                                  >
                                    <polyline points="6 9 12 15 18 9" />
                                  </svg>
                                </button>
                              </td>
                            </tr>

                            {isExpanded && (
                              <tr className="campaign-expanded-row">
                                <td colSpan={9} style={{ padding: 0 }}>
                                  <div className="campaign-lead-drawer">
                                    <div className="campaign-drawer-grid">
                                      <div className="campaign-drawer-col">
                                        <span className="campaign-drawer-label">Prospect Context</span>
                                        <div className="campaign-drawer-content">
                                          {lead.email && (
                                            <p><strong>Email:</strong> {lead.email}</p>
                                          )}
                                          <p><strong>Use Case / Notes:</strong> {lead.use_case || lead.custom_notes || 'None provided'}</p>
                                          {lead.engagement_action && (
                                            <p><strong>Engagement:</strong> {lead.engagement_action}</p>
                                          )}
                                          {lead.industry && (
                                            <p><strong>Industry:</strong> {lead.industry}</p>
                                          )}
                                        </div>
                                      </div>
                                      <div className="campaign-drawer-col">
                                        <span className="campaign-drawer-label">Call Telephony</span>
                                        <div className="campaign-drawer-content">
                                          <p><strong>Call ID:</strong> {lead.call_id || '—'}</p>
                                          <p><strong>Attempts:</strong> {lead.attempts}</p>
                                          <p><strong>Started:</strong> {formatDateTime(lead.started_at)}</p>
                                          <p><strong>Ended:</strong> {formatDateTime(lead.ended_at)}</p>
                                        </div>
                                      </div>
                                    </div>
                                  </div>
                                </td>
                              </tr>
                            )}
                          </React.Fragment>
                        )
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </>
      ) : (
        <div className="campaign-empty-view">
          <div className="campaign-empty-icon">
            <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
              <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z" />
            </svg>
          </div>
          <h2>Ready to Launch Outbound Calling Campaigns</h2>
          <p>Upload a CSV list of 50–100+ prospects to automatically dial and qualify leads sequentially with 1 click.</p>
          <button className="btn-start" onClick={() => setUploadModalOpen(true)}>
            + Create Your First Campaign
          </button>
        </div>
      )}

      {/* CSV Upload Modal */}
      <CampaignUploadModal
        isOpen={uploadModalOpen}
        onClose={() => setUploadModalOpen(false)}
        onCreated={(newCampId) => {
          setActiveCampaignId(newCampId)
          fetchCampaignsList()
        }}
        tenantId={tenantId}
        botConfig={botConfig}
      />
    </div>
  )
}

function SmallSpinner() {
  return (
    <svg
      width="12"
      height="12"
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
