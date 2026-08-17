import { Card, CardContent } from '@pipecat-ai/voice-ui-kit'
import type { LeadBrief, LeadSummary } from '../api'
import { dispositionStyle, sentimentStyle } from '../disposition'

function formatTalkTime(totalSecs?: number | null): string {
  if (typeof totalSecs !== 'number' || !Number.isFinite(totalSecs) || totalSecs < 0) return '—'
  const h = Math.floor(totalSecs / 3600)
  const m = Math.floor((totalSecs % 3600) / 60)
  const s = Math.round(totalSecs % 60)
  if (h > 0) return `${h}h ${m.toString().padStart(2, '0')}m`
  return `${m}m ${s.toString().padStart(2, '0')}s`
}

function formatDate(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return '—'
  const now = new Date()
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const yestStart = new Date(todayStart.getTime() - 86400000)
  if (d >= todayStart) return `Today ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
  if (d >= yestStart) return `Yesterday ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

interface LeadDashboardProps {
  summary: LeadSummary
  onBack: () => void
  onSelectCall: (callId: string) => void
  onNewCall: (prefill: Partial<LeadBrief>) => void
  onDeleteCall?: (callId: string | string[]) => void
}

export default function LeadDashboard({ summary, onBack, onSelectCall, onNewCall, onDeleteCall }: LeadDashboardProps) {
  const lead = summary.lead_context
  const name = lead?.lead_name || summary.phone_number
  const company = lead?.company_name
  const role = lead?.role
  const initial = (name || '?').charAt(0).toUpperCase()

  const outcomeStyle = dispositionStyle(summary.latest_outcome)
  const sentStyle = sentimentStyle(summary.latest_sentiment)

  return (
    <div className="lead-dashboard">
      <div className="lead-dash-head">
        <button className="back-btn" onClick={onBack}>
          <ChevronLeftIcon />
          Back
        </button>
        <div className="lead-dash-avatar">{initial}</div>
        <div className="lead-dash-identity">
          <h1 className="lead-dash-name">{name}</h1>
          <div className="lead-dash-meta">
            {company && company !== 'your company' && <span>{company}</span>}
            {company && company !== 'your company' && role && <span className="lead-dash-sep">·</span>}
            {role && <span>{role}</span>}
          </div>
          <div className="lead-dash-phone">{summary.phone_number}</div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {onDeleteCall && (
            <button
              className="btn-outline"
              style={{ color: '#ef4444', borderColor: 'rgba(239, 68, 68, 0.3)', gap: 6 }}
              onClick={() => {
                if (confirm(`Delete all ${summary.calls.length} call(s) for ${name}?`)) {
                  onDeleteCall(summary.calls.map(c => c.call_id))
                }
              }}
              title="Delete lead and all call history"
            >
              <TrashIcon />
              Delete Lead
            </button>
          )}
          <button
            className="btn-start lead-dash-new-call"
            onClick={() => onNewCall({
              lead_name: lead?.lead_name || '',
              company_name: lead?.company_name || '',
              role: lead?.role || '',
              phone_number: summary.phone_number,
            })}
          >
            <PhoneIcon />
            New Call
          </button>
        </div>
      </div>

      <div className="lead-dash-stats">
        <div className="lead-stat-card">
          <div className="lead-stat-value">{summary.total_calls}</div>
          <div className="lead-stat-label">Total calls</div>
        </div>
        <div className="lead-stat-card">
          <div className="lead-stat-value">{formatTalkTime(summary.total_talk_secs)}</div>
          <div className="lead-stat-label">Talk time</div>
        </div>
        <div className="lead-stat-card">
          <span
            className="disposition-badge"
            style={{ color: outcomeStyle.fg, background: outcomeStyle.bg, border: `1px solid ${outcomeStyle.border}` }}
          >
            <span className="dot" style={{ background: outcomeStyle.dot, color: outcomeStyle.dot }} />
            {outcomeStyle.label}
          </span>
          <div className="lead-stat-label">Latest outcome</div>
        </div>
        <div className="lead-stat-card">
          <span
            className="disposition-badge"
            style={{ color: sentStyle.fg, background: sentStyle.bg, border: `1px solid ${sentStyle.border}` }}
          >
            {sentStyle.arrow} {sentStyle.label}
          </span>
          <div className="lead-stat-label">Sentiment</div>
        </div>
      </div>

      <div className="lead-dash-body">
        <Card className="disposition-card lead-dash-history">
          <CardContent style={{ padding: 0 }}>
            <div className="disposition-section-label lead-dash-section-title">Call History</div>
            <div className="lead-call-history-list">
              {summary.calls.map((c, idx) => {
                const cs = dispositionStyle(c.outcome)
                const sent = sentimentStyle(c.ai_summary?.lead_sentiment)
                return (
                  <div key={c.call_id} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <button className="lead-call-entry" onClick={() => onSelectCall(c.call_id)} style={{ flex: 1 }}>
                      <span className="lead-call-entry-num">{summary.calls.length - idx}</span>
                      <div className="lead-call-entry-body">
                        <div className="lead-call-entry-top">
                          <span className="lead-call-entry-date">{formatDate(c.started_at)}</span>
                          <span
                            className="disposition-badge lead-call-entry-badge"
                            style={{ color: cs.fg, background: cs.bg, border: `1px solid ${cs.border}` }}
                          >
                            {cs.label}
                          </span>
                          <span
                            className="disposition-badge lead-call-entry-badge"
                            style={{ color: sent.fg, background: sent.bg, border: `1px solid ${sent.border}` }}
                          >
                            {sent.arrow} {sent.label}
                          </span>
                        </div>
                        {c.ai_summary?.summary && (
                          <p className="lead-call-entry-summary">{c.ai_summary.summary}</p>
                        )}
                      </div>
                    </button>
                    {onDeleteCall && (
                      <button
                        className="call-delete-btn"
                        style={{ opacity: 0.7, padding: 8 }}
                        onClick={(e) => {
                          e.stopPropagation()
                          if (confirm(`Delete this call with ${name}?`)) {
                            onDeleteCall(c.call_id)
                          }
                        }}
                        title="Delete this call"
                      >
                        <TrashIcon />
                      </button>
                    )}
                  </div>
                )
              })}
            </div>
          </CardContent>
        </Card>

        <Card className="disposition-card lead-dash-highlights">
          <CardContent style={{ padding: 0 }}>
            <div className="disposition-section-label lead-dash-section-title">Key Highlights</div>
            {summary.key_highlights.length > 0 ? (
              <div className="highlight-list lead-dash-highlight-list">
                {summary.key_highlights.map((h, i) => (
                  <div key={i} className="highlight-item">{h}</div>
                ))}
              </div>
            ) : (
              <div className="lead-dash-no-highlights">No highlights yet.</div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function ChevronLeftIcon() {
  return (
    <svg width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24">
      <polyline points="15 18 9 12 15 6" />
    </svg>
  )
}

function PhoneIcon() {
  return (
    <svg width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24">
      <path d="M22 16.92v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.5 19.5 0 01-6-6 19.79 19.79 0 01-3.07-8.67A2 2 0 014.11 2h3a2 2 0 012 1.72 12.84 12.84 0 00.7 2.81 2 2 0 01-.45 2.11L8.09 9.91a16 16 0 006 6l1.27-1.27a2 2 0 012.11-.45 12.84 12.84 0 002.81.7A2 2 0 0122 16.92z" />
    </svg>
  )
}

function TrashIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <polyline points="3 6 5 6 21 6" />
      <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
      <line x1="10" y1="11" x2="10" y2="17" />
      <line x1="14" y1="11" x2="14" y2="17" />
    </svg>
  )
}
