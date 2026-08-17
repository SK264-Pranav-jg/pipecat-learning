import { Card, CardContent, DataList } from '@pipecat-ai/voice-ui-kit'
import type { AiSummary, CallInsights } from '../api'
import { dispositionStyle } from '../disposition'

function formatDuration(startedAt?: string | null, endedAt?: string | null, durationSecs?: number | null): string {
  if (typeof durationSecs === 'number' && durationSecs > 0) {
    const m = Math.floor(durationSecs / 60)
    const s = durationSecs % 60
    return `${m}m ${s.toString().padStart(2, '0')}s`
  }
  if (!startedAt || !endedAt) return '—'
  const ms = new Date(endedAt).getTime() - new Date(startedAt).getTime()
  if (!Number.isFinite(ms) || ms < 0) return '—'
  const totalSec = Math.round(ms / 1000)
  const m = Math.floor(totalSec / 60)
  const s = totalSec % 60
  return `${m}m ${s.toString().padStart(2, '0')}s`
}

interface DispositionPanelProps {
  insights: CallInsights
  onNewCall: () => void
  // True while the row is saved but the AI summary (a ~15-20s Bedrock call)
  // hasn't landed yet — shows skeleton placeholders instead of leaving the
  // summary/highlights/next-steps sections looking broken or empty.
  summaryPending?: boolean
}

export default function DispositionPanel({ insights, onNewCall, summaryPending }: DispositionPanelProps) {
  const summary: AiSummary | null = insights.ai_summary || (insights as any).summary || null
  const isPending = (summaryPending ?? insights.summary_pending) && !insights.outcome && !summary
  const style = dispositionStyle(insights.outcome || (isPending ? undefined : 'Call interrupted'))
  const lead = insights.lead_context

  const data: Record<string, string> = {
    Lead: lead?.lead_name || '—',
    Company: (lead?.company_name && lead.company_name !== 'your company') ? lead.company_name : '—',
    Line: insights.phone_number || '—',
    Duration: formatDuration(insights.started_at, insights.ended_at, insights.call_duration_secs),
    Sentiment: isPending ? '—' : summary?.lead_sentiment || '—',
  }
  if (!isPending && summary?.meeting_time) data['Meeting time'] = summary.meeting_time

  const transcriptLines = (insights.transcript || '')
    .split('\n')
    .map(l => l.trim())
    .filter(Boolean)

  return (
    <div className="disposition-view">
      <div className="disposition-head">
        <div>
          <span className="brief-eyebrow">Disposition</span>
          <h1 className="brief-heading" style={{ marginTop: 4 }}>Call complete</h1>
        </div>
        <span
          className="disposition-badge"
          style={{ color: style.fg, background: style.bg, border: `1px solid ${style.border}` }}
        >
          {isPending ? <SmallSpinner /> : (
            <span className="dot" style={{ background: style.dot, color: style.dot }} />
          )}
          {isPending ? 'Generating summary…' : style.label}
        </span>
      </div>

      <Card className="disposition-card">
        <CardContent style={{ padding: 0 }}>
          <div className="disposition-section dl-mono">
            <div className="disposition-section-label">Call</div>
            <DataList data={data} />
          </div>

          <div className="disposition-section">
            <div className="disposition-section-label">Summary</div>
            {isPending ? (
              <SkeletonLines lines={3} />
            ) : (
              <p className="disposition-summary">{summary?.summary || 'No summary available.'}</p>
            )}
          </div>

          {isPending ? (
            <div className="disposition-section">
              <div className="disposition-section-label">Key highlights</div>
              <SkeletonLines lines={2} />
            </div>
          ) : summary?.key_highlights?.length ? (
            <div className="disposition-section">
              <div className="disposition-section-label">Key highlights</div>
              <div className="highlight-list">
                {summary.key_highlights.map((h: string, i: number) => (
                  <div key={i} className="highlight-item">{h}</div>
                ))}
              </div>
            </div>
          ) : null}

          {!isPending && summary?.next_steps && (
            <div className="disposition-section">
              <div className="disposition-section-label">Next steps</div>
              <p className="disposition-summary">{summary.next_steps}</p>
            </div>
          )}

          <div className="disposition-section">
            <div className="disposition-section-label">Transcript</div>
            {transcriptLines.length === 0 ? (
              <p className="hint" style={{ padding: '8px 0' }}>No transcript recorded for this call.</p>
            ) : (
              <div className="transcript-body" style={{ maxHeight: 320 }}>
                {transcriptLines.map((line, i) => {
                  const colonIdx = line.indexOf(':')
                  let isUser = false
                  let role = 'AI'
                  let text = line
                  if (colonIdx !== -1) {
                    const rolePart = line.slice(0, colonIdx).trim().toLowerCase()
                    isUser = rolePart === 'user' || rolePart === 'lead' || rolePart === 'prospect' || rolePart === 'you'
                    role = isUser ? 'You' : 'AI'
                    text = line.slice(colonIdx + 1).trim()
                  }
                  return (
                    <div key={i} className={`turn ${isUser ? 'user' : 'bot'}`}>
                      <span className="turn-role">{role}</span>
                      <span className="turn-text">{text}</span>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      <div className="disposition-actions">
        <button className="btn-outline" onClick={onNewCall}>Start another call</button>
      </div>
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

function SkeletonLines({ lines }: { lines: number }) {
  return (
    <div className="skeleton-lines">
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className="skeleton-line" style={{ width: i === lines - 1 ? '70%' : '100%' }} />
      ))}
    </div>
  )
}