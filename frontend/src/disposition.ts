import type { Disposition } from './api'

export const DISPOSITIONS: Disposition[] = [
  'Interested',
  'Not Interested',
  'Follow-up Required',
  'Meeting Booked',
  'Technical difficulties',
  'Call interrupted',
]

interface DispositionStyle {
  label: string
  dot: string
  fg: string
  bg: string
  border: string
}

const STYLES: Record<string, DispositionStyle> = {
  'Meeting Booked': {
    label: 'Meeting booked',
    dot: 'var(--gold)',
    fg: '#fcc057',
    bg: 'rgba(252, 192, 87, 0.14)',
    border: 'rgba(252, 192, 87, 0.35)',
  },
  Interested: {
    label: 'Interested',
    dot: 'var(--teal-mid)',
    fg: '#5fb8ab',
    bg: 'rgba(45, 127, 116, 0.16)',
    border: 'rgba(45, 127, 116, 0.38)',
  },
  'Follow-up Required': {
    label: 'Follow-up required',
    dot: 'var(--olive)',
    fg: '#c7c785',
    bg: 'rgba(166, 166, 93, 0.14)',
    border: 'rgba(166, 166, 93, 0.34)',
  },
  'Not Interested': {
    label: 'Not interested',
    dot: 'var(--slate-muted)',
    fg: '#9db3b3',
    bg: 'rgba(92, 122, 122, 0.16)',
    border: 'rgba(92, 122, 122, 0.34)',
  },
  'Technical difficulties': {
    label: 'Technical difficulties',
    dot: '#f59e0b',
    fg: '#fbbf24',
    bg: 'rgba(245, 158, 11, 0.14)',
    border: 'rgba(245, 158, 11, 0.35)',
  },
  'Call interrupted': {
    label: 'Call interrupted',
    dot: '#94a3b8',
    fg: '#cbd5e1',
    bg: 'rgba(148, 163, 184, 0.14)',
    border: 'rgba(148, 163, 184, 0.35)',
  },
  COMPLETED: {
    label: 'Completed',
    dot: 'var(--teal-mid)',
    fg: '#5fb8ab',
    bg: 'rgba(45, 127, 116, 0.16)',
    border: 'rgba(45, 127, 116, 0.38)',
  },
  NOT_ANSWERED: {
    label: 'Not answered',
    dot: 'var(--slate-muted)',
    fg: '#9db3b3',
    bg: 'rgba(92, 122, 122, 0.16)',
    border: 'rgba(92, 122, 122, 0.34)',
  },
  BUSY: {
    label: 'Busy',
    dot: 'var(--slate-muted)',
    fg: '#9db3b3',
    bg: 'rgba(92, 122, 122, 0.16)',
    border: 'rgba(92, 122, 122, 0.34)',
  },
  FAILED: {
    label: 'Failed',
    dot: '#ef4444',
    fg: '#f87171',
    bg: 'rgba(239, 68, 68, 0.14)',
    border: 'rgba(239, 68, 68, 0.35)',
  },
}

export function dispositionStyle(outcome: Disposition | null | undefined): DispositionStyle {
  if (outcome) {
    if (STYLES[outcome]) return STYLES[outcome]
    // Case-insensitive / normalized lookup fallback
    const key = Object.keys(STYLES).find(k => k.toLowerCase() === outcome.toLowerCase())
    if (key) return STYLES[key]
    return {
      label: outcome.replace(/_/g, ' '),
      dot: 'var(--slate-muted)',
      fg: '#9db3b3',
      bg: 'rgba(92, 122, 122, 0.16)',
      border: 'rgba(92, 122, 122, 0.34)',
    }
  }
  return {
    label: 'Pending',
    dot: 'var(--text-3)',
    fg: 'var(--text-3)',
    bg: 'transparent',
    border: 'var(--border)',
  }
}

export type Sentiment = 'positive' | 'neutral' | 'negative'

interface SentimentStyle {
  label: string
  arrow: '↑' | '→' | '↓'
  fg: string
  bg: string
  border: string
}

const SENTIMENT_STYLES: Record<Sentiment, SentimentStyle> = {
  positive: {
    label: 'Positive',
    arrow: '↑',
    fg: '#5fb8ab',
    bg: 'rgba(45, 127, 116, 0.16)',
    border: 'rgba(45, 127, 116, 0.38)',
  },
  neutral: {
    label: 'Neutral',
    arrow: '→',
    fg: '#9db3b3',
    bg: 'rgba(92, 122, 122, 0.16)',
    border: 'rgba(92, 122, 122, 0.34)',
  },
  negative: {
    label: 'Negative',
    arrow: '↓',
    fg: '#ef8a8a',
    bg: 'rgba(239, 68, 68, 0.12)',
    border: 'rgba(239, 68, 68, 0.32)',
  },
}

export function sentimentStyle(sentiment: Sentiment | null | undefined): SentimentStyle {
  if (sentiment && SENTIMENT_STYLES[sentiment]) return SENTIMENT_STYLES[sentiment]
  return {
    label: 'Pending',
    arrow: '→',
    fg: 'var(--text-3)',
    bg: 'transparent',
    border: 'var(--border)',
  }
}