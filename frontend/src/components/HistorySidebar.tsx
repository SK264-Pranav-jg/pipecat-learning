import { useMemo, useState } from 'react'
import { LED } from '@pipecat-ai/voice-ui-kit'
import type { CallListItem, Disposition } from '../api'

const LED_CLASS: Record<string, string> = {
  'Meeting Booked': 'led-violet',
  Interested: 'led-green',
  'Follow-up Required': 'led-amber',
  'Not Interested': 'led-slate',
}

function ledClass(outcome: Disposition | null | undefined): string {
  return (outcome && LED_CLASS[outcome]) || 'led-pending'
}

function formatDate(iso: string): string {
  const d = new Date(iso)
  const now = new Date()
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const yestStart = new Date(todayStart.getTime() - 86400000)
  if (d >= todayStart) return `Today ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
  if (d >= yestStart) return `Yesterday ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' })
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

function ChevronIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="9 18 15 12 9 6" />
    </svg>
  )
}

interface LeadGroup {
  key: string
  phoneNumber: string | null
  name: string
  company?: string
  calls: CallListItem[]
}

function groupByLead(calls: CallListItem[]): LeadGroup[] {
  const order: string[] = []
  const groups = new Map<string, LeadGroup>()

  for (const c of calls) {
    // Calls with no phone number can't be grouped with anything else — give
    // each its own singleton group keyed by call_id.
    const key = c.phone_number || `call:${c.call_id}`
    let group = groups.get(key)
    if (!group) {
      group = {
        key,
        phoneNumber: c.phone_number,
        name: c.lead_context?.lead_name || c.phone_number || 'Unknown lead',
        company: c.lead_context?.company_name,
        calls: [],
      }
      groups.set(key, group)
      order.push(key)
    }
    group.calls.push(c)
    // Calls are already sorted most-recent-first; prefer the freshest
    // lead_context for the group's display name/company.
    if (!group.company && c.lead_context?.company_name) group.company = c.lead_context.company_name
  }

  return order.map(key => groups.get(key)!)
}

interface HistorySidebarProps {
  calls: CallListItem[]
  selectedId: string | null
  sidebarOpen: boolean
  onSelect: (callId: string) => void
  onDelete: (callId: string) => void
  onSelectLead: (phoneNumber: string) => void
}

export default function HistorySidebar({ calls, selectedId, sidebarOpen, onSelect, onDelete, onSelectLead }: HistorySidebarProps) {
  // API already limits to 50 calls, but this ensures no performance issues
  // if the limit is increased in the future
  const displayCalls = calls.slice(0, 50)
  const hasMore = calls.length > 50
  const groups = useMemo(() => groupByLead(displayCalls), [displayCalls])
  const [expanded, setExpanded] = useState<Set<string>>(new Set())

  const toggleExpanded = (key: string) => {
    setExpanded(prev => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  return (
    <aside className={`sidebar ${sidebarOpen ? 'open' : 'closed'}`}>
      <div className="sidebar-head">
        <span className="sidebar-title">Leads</span>
        {groups.length > 0 && <span className="sidebar-count">{groups.length}</span>}
      </div>

      {groups.length === 0 ? (
        <div className="sidebar-empty">No calls yet</div>
      ) : (
        <ul className="session-list">
          {groups.map(group => {
            const isOpen = expanded.has(group.key)
            const latestOutcome = group.calls[0]?.outcome
            return (
              <li key={group.key} className="lead-group">
                <div className="lead-group-header">
                  <button
                    className="lead-item"
                    onClick={() => group.phoneNumber && onSelectLead(group.phoneNumber)}
                    disabled={!group.phoneNumber}
                  >
                    <div className="call-item">
                      <span className="call-item-led">
                        <LED on classNames={{ on: ledClass(latestOutcome) }} />
                      </span>
                      <div className="call-item-body">
                        <span className="session-item-title">{group.name}</span>
                        {group.company && <span className="call-item-company">{group.company}</span>}
                        <span className="session-item-date">{formatDate(group.calls[0].created_at)}</span>
                      </div>
                    </div>
                  </button>
                  {group.calls.length > 1 && (
                    <span className="lead-call-count">{group.calls.length}</span>
                  )}
                  <button
                    className={`lead-chevron ${isOpen ? 'open' : ''}`}
                    onClick={() => toggleExpanded(group.key)}
                    title={isOpen ? 'Collapse' : 'Expand'}
                  >
                    <ChevronIcon />
                  </button>
                </div>

                {isOpen && (
                  <ul className="lead-call-list">
                    {group.calls.map(c => (
                      <li key={c.call_id} className="session-list-item">
                        <button
                          className={`session-item sub-item ${selectedId === c.call_id ? 'active' : ''}`}
                          onClick={() => onSelect(c.call_id)}
                        >
                          <div className="call-item">
                            <span className="call-item-led">
                              <LED on classNames={{ on: ledClass(c.outcome) }} />
                            </span>
                            <div className="call-item-body">
                              <span className="session-item-date">{formatDate(c.created_at)}</span>
                            </div>
                          </div>
                        </button>
                        <button
                          className="call-delete-btn"
                          onClick={(e) => {
                            e.stopPropagation()
                            if (confirm(`Delete this call with ${group.name}?`)) {
                              onDelete(c.call_id)
                            }
                          }}
                          title="Delete this call"
                        >
                          <TrashIcon />
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            )
          })}
          {hasMore && (
            <li className="sidebar-more">
              Showing 50 most recent calls
            </li>
          )}
        </ul>
      )}
    </aside>
  )
}
