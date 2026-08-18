import React, { useCallback, useEffect, useRef, useState } from 'react'
import { PipecatClient, RTVIEvent } from '@pipecat-ai/client-js'
import {
  PipecatClientAudio,
  PipecatClientMicToggle,
  PipecatClientProvider,
  VoiceVisualizer,
  usePipecatClient,
  usePipecatClientTransportState,
  useRTVIClientEvent,
} from '@pipecat-ai/client-react'
import { SmallWebRTCTransport } from '@pipecat-ai/small-webrtc-transport'

import {
  API_URL,
  createCallContext,
  createVobizCall,
  deleteCall,
  getCallInsights,
  getLeadSummary,
  hangupVobizCall,
  listCalls,
  subscribeToCallEvents,
} from './api'
import type { BotConfig, CallInsights, CallListItem, LeadBrief, LeadSummary, PreCallContext } from './api'
import BriefForm from './components/BriefForm'
import DispositionPanel from './components/DispositionPanel'
import HistorySidebar from './components/HistorySidebar'
import LeadDashboard from './components/LeadDashboard'
import CampaignDashboard from './components/CampaignDashboard'
import KnowledgeBaseView from './components/KnowledgeBaseView'

// The websocket transport's mic capture requests plain `{ audio: true }` with
// no way to pass constraints through PipecatClientOptions. Without echo
// cancellation, the bot's own TTS played back through speakers bleeds into
// the mic and gets transcribed as fake user speech, stalling turn detection.
if (navigator.mediaDevices?.getUserMedia) {
  const nativeGetUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
  navigator.mediaDevices.getUserMedia = (constraints?: MediaStreamConstraints) => {
    if (!constraints?.audio) return nativeGetUserMedia(constraints)
    const audio = constraints.audio === true ? {} : constraints.audio
    return nativeGetUserMedia({
      ...constraints,
      audio: {
        ...audio,
        echoCancellation: { ideal: true },      // Strong echo cancellation
        noiseSuppression: { ideal: true },      // Strong noise suppression
        autoGainControl: { ideal: true },       // Strong auto gain
        // Additional advanced constraints for better noise filtering:
        sampleRate: { ideal: 16000 },          // Match pipeline sample rate
        channelCount: { ideal: 1 },            // Mono (reduces noise)
      },
    })
  }
}

function createPipecatClient() {
  return new PipecatClient({
    transport: new SmallWebRTCTransport(),
    enableMic: true,
    enableCam: false,
  })
}

const SafeProvider = PipecatClientProvider as unknown as React.ComponentType<{
  client: PipecatClient
  children: React.ReactNode
}>

export default function App() {
  const [clientKey, setClientKey] = useState(0)
  const clientRef = useRef<PipecatClient>(createPipecatClient())

  const recreateClient = useCallback(() => {
    try {
      clientRef.current.disconnect().catch(() => { })
    } catch { }
    clientRef.current = createPipecatClient()
    setClientKey(k => k + 1)
  }, [])

  return (
    <div className="vkui-root dark">
      <SafeProvider key={clientKey} client={clientRef.current}>
        <PipecatClientAudio />
        <VoiceApp onRecreateClient={recreateClient} />
      </SafeProvider>
    </div>
  )
}

// ── Types ─────────────────────────────────────────────────────────────────────

type AgentState = 'idle' | 'connecting' | 'listening' | 'thinking' | 'speaking'
// 'call' is the browser-mic session (Pipecat websocket in this tab).
// 'dialing' is a real Ozonetel call — the audio is entirely between
// Ozonetel and the backend, so this tab has no live transport state for it,
// just a "call in progress" view that polls for the call to end.
type Stage = 'brief' | 'call' | 'dialing' | 'disposition'

interface SavedAppState {
  stage?: Stage
  appMode?: 'single_call' | 'campaigns' | 'knowledge_base'
  currentCallId?: string | null
  currentBrief?: PreCallContext | null
  insights?: CallInsights | null
  summaryPending?: boolean
  selectedId?: string | null
  selectedLeadPhone?: string | null
}

function loadSavedAppState(): SavedAppState {
  try {
    const raw = sessionStorage.getItem('colcaAppState')
    if (raw) return JSON.parse(raw)
  } catch { }
  return {}
}

// ── Main component ────────────────────────────────────────────────────────────

type TranscriptTurn = { role: 'user' | 'assistant'; content: string; timestamp: string }

function VoiceApp({ onRecreateClient }: { onRecreateClient: () => void }) {
  const client = usePipecatClient()
  const transportState = usePipecatClientTransportState()
  const [transcript, setTranscript] = useState<TranscriptTurn[]>([])
  useRTVIClientEvent(
    RTVIEvent.ServerMessage,
    useCallback((msg: any) => {
      const data = msg?.data ?? msg
      if (data?.type === 'transcript-update' && data?.role && data?.content) {
        const text = data.content.trim()
        if (!text) return
        setTranscript(prev => {
          if (prev.length > 0) {
            const last = prev[prev.length - 1]
            if (last.role === data.role && last.content === text) {
              return prev
            }
          }
          return [...prev, { role: data.role, content: text, timestamp: data.timestamp || new Date().toISOString() }]
        })
      }
    }, [])
  )

  const transcriptContainerRef = useRef<HTMLDivElement>(null)
  const transcriptEndRef = useRef<HTMLDivElement>(null)
  const userScrolledUpRef = useRef(false)
  const [agentState, setAgentState] = useState<AgentState>('idle')
  const [toolActive, setToolActive] = useState(false)
  const [toolName, setToolName] = useState('')

  const savedState = useRef<SavedAppState>(loadSavedAppState()).current

  // Call lifecycle state — restored from sessionStorage on page refresh
  const [stage, setStage] = useState<Stage>(() => savedState.stage || 'brief')
  const [appMode, setAppMode] = useState<'single_call' | 'campaigns' | 'knowledge_base'>(() => savedState.appMode || 'single_call')
  const [currentCallId, setCurrentCallId] = useState<string | null>(() => savedState.currentCallId || null)
  const [currentBrief, setCurrentBrief] = useState<PreCallContext | null>(() => savedState.currentBrief || null)
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const [insights, setInsights] = useState<CallInsights | null>(() => savedState.insights || null)
  const [loadingInsights, setLoadingInsights] = useState(false)
  const [summaryPending, setSummaryPending] = useState(() => savedState.summaryPending || false)

  // Bot configuration state — synced with BriefForm and localStorage
  const [botConfig, setBotConfig] = useState<BotConfig>(() => {
    try {
      const saved = localStorage.getItem('colcaBotConfig')
      if (saved) return JSON.parse(saved)
    } catch { }
    return {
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
  })

  // History sidebar state — initialize directly from localStorage to prevent initial blank flash
  const [selectedCompany, setSelectedCompany] = useState<string>(() => {
    try {
      const saved = localStorage.getItem('colcaBotConfig')
      if (saved) {
        const parsed = JSON.parse(saved)
        return (parsed.client_company || '').trim()
      }
    } catch { }
    return ''
  })

  // Refresh botConfig when switching tabs/modes
  useEffect(() => {
    try {
      const saved = localStorage.getItem('colcaBotConfig')
      if (saved) {
        const parsed = JSON.parse(saved)
        setBotConfig(parsed)
        if (parsed.client_company) setSelectedCompany(parsed.client_company)
      }
    } catch { }
  }, [appMode])
  const [calls, setCalls] = useState<CallListItem[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(() => savedState.selectedId || null)
  const [histInsights, setHistInsights] = useState<CallInsights | null>(null)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(true)

  // Lead dashboard state
  const [selectedLeadPhone, setSelectedLeadPhone] = useState<string | null>(() => savedState.selectedLeadPhone || null)
  const [leadSummary, setLeadSummary] = useState<LeadSummary | null>(null)
  const [leadLoading, setLeadLoading] = useState(false)
  const [leadError, setLeadError] = useState<string | null>(null)
  const [prefillLead, setPrefillLead] = useState<Partial<LeadBrief> | null>(null)
  const [telephonyConnected, setTelephonyConnected] = useState(false)

  const isConnected = transportState === 'ready' || transportState === 'connected'
  const isConnecting = transportState === 'connecting' || transportState === 'authenticating'

  // ── Agent state events ────────────────────────────────────────────────────

  useRTVIClientEvent(RTVIEvent.BotStartedSpeaking, useCallback(() => setAgentState('speaking'), []))
  useRTVIClientEvent(RTVIEvent.BotStoppedSpeaking, useCallback(() => setAgentState('listening'), []))
  useRTVIClientEvent(RTVIEvent.UserStartedSpeaking, useCallback(() => setAgentState('listening'), []))
  useRTVIClientEvent(RTVIEvent.UserStoppedSpeaking, useCallback(() => setAgentState('thinking'), []))
  useRTVIClientEvent(RTVIEvent.BotLlmStarted, useCallback(() => setAgentState('thinking'), []))
  useRTVIClientEvent(
    RTVIEvent.LLMFunctionCallStarted,
    useCallback((data: { function_name?: string }) => {
      setToolActive(true)
      setToolName((data?.function_name ?? '').replace(/_/g, ' '))
    }, [])
  )
  useRTVIClientEvent(
    RTVIEvent.LLMFunctionCallStopped,
    useCallback(() => setTimeout(() => setToolActive(false), 1800), [])
  )

  // ── History data ──────────────────────────────────────────────────────────

  const fetchCalls = useCallback(async (company?: string) => {
    try {
      const activeTenant = company !== undefined ? company : selectedCompany
      if (!activeTenant || !activeTenant.trim()) {
        setCalls([])
        return
      }
      setCalls(await listCalls(30, activeTenant.trim()))
    } catch {
      /* backend not yet running, or no API key configured for this dev session */
    }
  }, [selectedCompany])

  useEffect(() => { fetchCalls(selectedCompany) }, [selectedCompany, fetchCalls])

  const viewHistoricalCall = useCallback(async (callId: string) => {
    setSelectedId(callId)
    setSelectedLeadPhone(null)
    setStage('brief') // leave any active call view; historical view renders independently below
    setHistoryLoading(true)
    setHistoryError(null)
    try {
      setHistInsights(await getCallInsights(callId, selectedCompany || undefined))
    } catch (e) {
      setHistInsights(null)
      setHistoryError(e instanceof Error ? e.message : 'Could not fetch insights for this call.')
    } finally {
      setHistoryLoading(false)
    }
  }, [selectedCompany])

  const clearHistorySelection = useCallback(() => {
    setSelectedId(null)
    setHistInsights(null)
    setHistoryError(null)
  }, [])

  const viewLeadDashboard = useCallback(async (phoneNumber: string) => {
    setSelectedId(null)
    setHistInsights(null)
    setStage('brief')
    setSelectedLeadPhone(phoneNumber)
    setLeadLoading(true)
    setLeadError(null)
    try {
      setLeadSummary(await getLeadSummary(phoneNumber, selectedCompany || undefined))
    } catch (e) {
      setLeadSummary(null)
      setLeadError(e instanceof Error ? e.message : 'Could not fetch lead details.')
    } finally {
      setLeadLoading(false)
    }
  }, [selectedCompany])

  const clearLeadSelection = useCallback(() => {
    setSelectedLeadPhone(null)
    setLeadSummary(null)
  }, [])

  const startNewCallForLead = useCallback((prefill: Partial<LeadBrief>) => {
    setPrefillLead(prefill)
    clearLeadSelection()
    setStage('brief')
  }, [clearLeadSelection])

  const handleDeleteCall = useCallback(async (callId: string | string[]) => {
    const ids = Array.isArray(callId) ? callId : [callId]
    const idSet = new Set(ids)

    // 1. Optimistically remove from local state immediately for instant feedback
    setCalls(prev => prev.filter(c => !idSet.has(c.call_id)))
    if (selectedId && idSet.has(selectedId)) {
      clearHistorySelection()
    }

    // 2. Perform backend deletion with allSettled so individual failures don't abort
    await Promise.allSettled(ids.map(id => deleteCall(id, selectedCompany || undefined)))
    await fetchCalls(selectedCompany)

    // 3. Refresh lead dashboard if currently viewing the deleted lead
    if (selectedLeadPhone) {
      try {
        const updated = await getLeadSummary(selectedLeadPhone, selectedCompany || undefined)
        if (!updated || !updated.calls || updated.calls.length === 0) {
          clearLeadSelection()
        } else {
          setLeadSummary(updated)
        }
      } catch {
        clearLeadSelection()
      }
    }
  }, [selectedId, selectedCompany, selectedLeadPhone, clearHistorySelection, clearLeadSelection, fetchCalls])

  // ── Call lifecycle: brief -> connect -> disposition ──────────────────────

  const goToDisposition = useCallback(async (callId: string, company?: string) => {
    setStage('disposition')
    setLoadingInsights(true)
    try {
      const data = await getCallInsights(callId, company)
      setInsights(data)
      setSummaryPending(data.summary_pending ?? (!data.outcome && !data.ai_summary))
    } catch {
      // Not found yet (backend still processing summary)
      setInsights({ call_id: callId } as CallInsights)
      setSummaryPending(true)
    } finally {
      setLoadingInsights(false)
    }
  }, [])

  // Browser test path: connects this tab's mic/speaker straight to the
  // pipeline over a real WebRTC peer connection. Nothing rings — it's for
  // trying out the bot without placing an actual phone call.
  const handleStartBrowser = useCallback(async (brief: PreCallContext) => {
    if (starting) return
    setStarting(true)
    setStartError(null)
    setTranscript([])
    try {
      const { call_id } = await createCallContext(brief)
      setCurrentCallId(call_id)
      setCurrentBrief(brief)
      clearHistorySelection()
      setStage('call') // show call screen immediately while connecting
      try {
        if (client && typeof client.initDevices === 'function') {
          await client.initDevices()
        }
      } catch (devErr) {
        console.warn('initDevices warning:', devErr)
      }
      await client?.connect({ connection_url: `${API_URL}/webrtc/offer?call_id=${encodeURIComponent(call_id)}` })
    } catch (e) {
      setStartError(e instanceof Error ? e.message : 'Could not start the call.')
      setStage('brief') // revert to brief form on failure
      setCurrentCallId(null)
    } finally {
      setStarting(false)
    }
  }, [client, starting, clearHistorySelection])

  // Real telephony path: Ozonetel dials brief.phone_number. The audio never
  // touches this browser tab — Ozonetel bridges straight to the backend's
  // /ws once the callee answers — so there's no transport to connect here,
  // just a "call in progress" view (see the dialing-poll effect below).
  const handleStartCall = useCallback(async (brief: PreCallContext) => {
    if (starting) return
    setStarting(true)
    setStartError(null)
    setTranscript([])
    try {
      const { call_id } = await createVobizCall(brief)
      setCurrentCallId(call_id)
      setCurrentBrief(brief)
      clearHistorySelection()
      setStage('dialing')
    } catch (e) {
      setStartError(e instanceof Error ? e.message : 'Could not place the call.')
      setCurrentCallId(null)
    } finally {
      setStarting(false)
    }
  }, [starting, clearHistorySelection])

  const [hangingUp, setHangingUp] = useState(false)

  const handleDisconnect = useCallback(async () => {
    try { await client?.disconnect() } catch (e) { console.error(e) }
  }, [client])

  const handleHangup = useCallback(async () => {
    if (!currentCallId || hangingUp) return
    setHangingUp(true)
    const activeCompany = currentBrief?.client_company || currentBrief?.company_name || selectedCompany
    try {
      await hangupVobizCall(currentCallId)
    } catch (e) {
      console.error('Hangup error:', e)
    } finally {
      setHangingUp(false)
      goToDisposition(currentCallId, activeCompany)
    }
  }, [currentCallId, hangingUp, currentBrief, selectedCompany, goToDisposition])

  const handleNewCall = useCallback(() => {
    onRecreateClient()
    setStage('brief')
    setCurrentCallId(null)
    setCurrentBrief(null)
    setInsights(null)
    setSelectedId(null)
    setSelectedLeadPhone(null)
    try {
      sessionStorage.removeItem('colcaAppState')
    } catch { }
  }, [onRecreateClient])

  // ── Session state persistence ─────────────────────────────────────────────
  useEffect(() => {
    const toSave: SavedAppState = {
      stage,
      appMode,
      currentCallId,
      currentBrief,
      insights,
      summaryPending,
      selectedId,
      selectedLeadPhone,
    }
    try {
      sessionStorage.setItem('colcaAppState', JSON.stringify(toSave))
    } catch { }
  }, [stage, appMode, currentCallId, currentBrief, insights, summaryPending, selectedId, selectedLeadPhone])

  // Restore sub-views or active connections on page reload
  useEffect(() => {
    if (savedState.selectedId) {
      viewHistoricalCall(savedState.selectedId)
    } else if (savedState.selectedLeadPhone) {
      viewLeadDashboard(savedState.selectedLeadPhone)
    } else if (savedState.stage === 'disposition' && savedState.currentCallId) {
      const activeCompany = savedState.currentBrief?.client_company || savedState.currentBrief?.company_name || selectedCompany
      goToDisposition(savedState.currentCallId, activeCompany)
    } else if (savedState.stage === 'call' && savedState.currentCallId) {
      client
        ?.connect({ connection_url: `${API_URL}/webrtc/offer?call_id=${encodeURIComponent(savedState.currentCallId)}` })
        .catch(console.error)
    }
  }, [])

  const prevConnected = useRef(false)

  useEffect(() => {
    if (isConnecting) { setAgentState('connecting'); return }
    if (!isConnected) {
      setAgentState('idle')
      if (prevConnected.current && currentCallId) {
        // Browser call just ended: move to the disposition view right away.
        const activeCompany = currentBrief?.client_company || currentBrief?.company_name || selectedCompany
        goToDisposition(currentCallId, activeCompany)
      }
    }
    prevConnected.current = isConnected
  }, [isConnected, isConnecting, currentCallId, currentBrief, selectedCompany, goToDisposition])

  // Real-time call tracking: uses Server-Sent Events (SSE) for instant 0ms push
  // notifications on call disconnect and summary arrival. Scoped to currentCallId
  // so the connection is persistent and not torn down during stage transitions.
  useEffect(() => {
    if (!currentCallId) return
    let cancelled = false
    const callId = currentCallId
    const activeCompany = currentBrief?.client_company || currentBrief?.company_name || selectedCompany

    // Instant 0ms push via Server-Sent Events (SSE)
    const unsubscribe = subscribeToCallEvents(
      callId,
      (event) => {
        if (cancelled) return
        if (event.type === 'CALL_CONNECTED') {
          setTelephonyConnected(true)
        } else if (event.type === 'CALL_DISCONNECTED') {
          setTelephonyConnected(false)
          if (event.insights) {
            setStage('disposition')
            setInsights(event.insights)
            setSummaryPending(false)
            setLoadingInsights(false)
            fetchCalls(activeCompany)
          } else {
            goToDisposition(callId, activeCompany)
          }
        } else if (event.type === 'SUMMARY_READY' && event.insights) {
          setInsights(event.insights)
          setSummaryPending(false)
          setLoadingInsights(false)
          fetchCalls(activeCompany)
        }
      },
      activeCompany || undefined
    )

    return () => {
      cancelled = true
      unsubscribe()
    }
  }, [currentCallId, currentBrief, selectedCompany, goToDisposition, fetchCalls])

  // Active polling retry loop for disposition screen summary (polls up to 3 times over 9s)
  useEffect(() => {
    if (stage !== 'disposition' || !currentCallId || !summaryPending) return
    let cancelled = false
    const callId = currentCallId
    const activeCompany = currentBrief?.client_company || currentBrief?.company_name || selectedCompany

    let pollCount = 0
    const interval = setInterval(async () => {
      if (cancelled) return
      pollCount++
      try {
        const callData = await getCallInsights(callId, activeCompany || undefined)
        if (callData && (callData.outcome || callData.ai_summary) && !cancelled) {
          setInsights(callData)
          setSummaryPending(false)
          setLoadingInsights(false)
          fetchCalls(activeCompany)
          clearInterval(interval)
          return
        }
      } catch {
        // Silently ignore during active poll retry
      }

      // After 3 retries (9 seconds), if still pending or call disconnected early, resolve gracefully
      if (pollCount >= 3 && !cancelled) {
        clearInterval(interval)
        setSummaryPending(false)
        setLoadingInsights(false)
        setInsights(prev => ({
          call_id: callId,
          ...(prev || {}),
          outcome: prev?.outcome || 'Call interrupted',
          ai_summary: prev?.ai_summary || {
            summary: 'Call disconnected or ended before conversation started.',
            key_points: [],
            key_highlights: [],
            prospect_sentiment: 'neutral',
            outcome: 'Call interrupted',
          },
          summary_pending: false,
        } as CallInsights))
      }
    }, 3000)

    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [stage, currentCallId, summaryPending, currentBrief, selectedCompany, fetchCalls])

  // ── Live transcript scroll ────────────────────────────────────────────────
  // Smart auto-scroll: only scrolls if the user is already at/near the bottom,
  // without fighting manual scroll when the user scrolls up.

  const handleTranscriptScroll = useCallback(() => {
    const container = transcriptContainerRef.current
    if (!container) return
    const distanceFromBottom = container.scrollHeight - container.scrollTop - container.clientHeight
    userScrolledUpRef.current = distanceFromBottom > 60
  }, [])

  useEffect(() => {
    const container = transcriptContainerRef.current
    if (!container || userScrolledUpRef.current) return
    container.scrollTo({ top: container.scrollHeight, behavior: 'smooth' })
  }, [transcript])

  // ── Render ────────────────────────────────────────────────────────────────

  const statusMap: Record<AgentState, string> = {
    idle: 'Ready to connect',
    connecting: 'Connecting…',
    listening: 'Listening',
    thinking: 'Thinking…',
    speaking: 'Speaking',
  }

  const botBarColor = agentState === 'speaking' ? '#fcc057' : '#2d7f74'
  const viewingHistory = selectedId !== null
  const viewingLead = selectedLeadPhone !== null

  return (
    <div className="shell">
      {/* ── Nav ─────────────────────────────────────── */}
      <header className="nav">
        <div className="nav-brand">
          <button className="sidebar-toggle" onClick={() => setSidebarOpen(o => !o)} title="Toggle history">
            <MenuIcon />
          </button>
          <img src="/logo.svg" alt="Colca AI" className="nav-logo" />
        </div>

          <div className="nav-mode-switcher">
            <button
              className={`nav-mode-tab ${appMode === 'single_call' ? 'active' : ''}`}
              onClick={() => {
                setAppMode('single_call')
                setSelectedId(null)
                setSelectedLeadPhone(null)
              }}
            >
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z" />
              </svg>
              Quick Call
            </button>
            <button
              className={`nav-mode-tab ${appMode === 'campaigns' ? 'active' : ''}`}
              onClick={() => {
                setAppMode('campaigns')
                setSelectedId(null)
                setSelectedLeadPhone(null)
              }}
            >
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <rect x="2" y="3" width="20" height="14" rx="2" ry="2" />
                <line x1="8" y1="21" x2="16" y2="21" />
                <line x1="12" y1="17" x2="12" y2="21" />
              </svg>
              Campaigns
            </button>
            <button
              className={`nav-mode-tab ${appMode === 'knowledge_base' ? 'active' : ''}`}
              onClick={() => {
                setAppMode('knowledge_base')
                setSelectedId(null)
                setSelectedLeadPhone(null)
              }}
            >
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
                <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
              </svg>
              Knowledge Base
            </button>
          </div>

          {!viewingHistory && !viewingLead && appMode === 'single_call' && (
            <nav className="stage-nav">
              <StageStep label="Brief" active={stage === 'brief'} done={stage !== 'brief'} />
              <span className="stage-sep">/</span>
              <StageStep
                label={stage === 'dialing' ? 'Dialing' : 'On the line'}
                active={stage === 'call' || stage === 'dialing'}
                done={stage === 'disposition'}
              />
              <span className="stage-sep">/</span>
              <StageStep label="Disposition" active={stage === 'disposition'} done={false} />
            </nav>
          )}

        <div className="nav-actions">
          {isConnected && (
            <button className="btn-end" onClick={handleDisconnect}>
              <PhoneOffIcon />
              End call
            </button>
          )}
          {stage === 'dialing' && (
            <button className="btn-end" onClick={handleHangup}>
              <PhoneOffIcon />
              Hang up
            </button>
          )}
        </div>
      </header>

      {/* ── Body ────────────────────────────────────── */}
      <div className="body">
        <HistorySidebar
          calls={calls}
          selectedId={selectedId}
          sidebarOpen={sidebarOpen}
          companyName={selectedCompany}
          onSelect={viewHistoricalCall}
          onDelete={handleDeleteCall}
          onSelectLead={viewLeadDashboard}
        />

        {/* ── Main ──────────────────────────────────── */}
        <main className="main">
          {viewingLead ? (
            leadLoading ? (
              <div className="disposition-loading-card">
                <div className="disposition-loading-ring">
                  <SpinnerIcon />
                </div>
                <h2 className="brief-heading" style={{ fontSize: 18, marginBottom: 4 }}>
                  Loading lead dashboard…
                </h2>
                <p className="hint">Fetching call history and aggregated insights for {selectedLeadPhone}.</p>
              </div>
            ) : leadSummary ? (
              <LeadDashboard
                summary={leadSummary}
                onBack={clearLeadSelection}
                onSelectCall={viewHistoricalCall}
                onNewCall={startNewCallForLead}
                onDeleteCall={handleDeleteCall}
              />
            ) : (
              <div className="disposition-loading-card">
                <h2 className="brief-heading" style={{ fontSize: 18, color: 'var(--amber)' }}>
                  Lead Summary Unavailable
                </h2>
                <p className="hint" style={{ maxWidth: 360, marginTop: 8, marginBottom: 20 }}>
                  {leadError || "Couldn't load details for this lead."}
                </p>
                <button className="btn-outline" onClick={clearLeadSelection}>
                  Back to Dashboard
                </button>
              </div>
            )
          ) : viewingHistory ? (
            <HistoricalView
              callId={selectedId}
              insights={histInsights}
              loading={historyLoading}
              error={historyError}
              onBack={clearHistorySelection}
              onRetry={() => selectedId && viewHistoricalCall(selectedId)}
            />
          ) : appMode === 'knowledge_base' ? (
            <KnowledgeBaseView
              activeCompany={selectedCompany || botConfig.client_company || 'Nimesa'}
              onCompanyChange={(comp) => {
                setSelectedCompany(comp)
                setBotConfig(prev => ({ ...prev, client_company: comp }))
              }}
              onPersonaExtracted={(extracted) => {
                setBotConfig(prev => ({
                  ...prev,
                  value_proposition: extracted.value_proposition || prev.value_proposition,
                  primary_outcome: extracted.primary_outcome || prev.primary_outcome,
                  pain_points: extracted.pain_points || prev.pain_points,
                }))
              }}
              onNavigateToQuickCall={() => setAppMode('single_call')}
              onNavigateToCampaigns={() => setAppMode('campaigns')}
            />
          ) : appMode === 'campaigns' ? (
            <CampaignDashboard
              tenantId={selectedCompany || botConfig.client_company || 'default'}
              botConfig={botConfig}
              onOpenSingleCall={() => setAppMode('single_call')}
            />
          ) : stage === 'brief' ? (
            <BriefForm
              onStartBrowser={handleStartBrowser}
              onStartCall={handleStartCall}
              starting={starting}
              error={startError}
              initialLead={prefillLead}
              onCompanyChange={setSelectedCompany}
              onBotConfigChange={(cfg) => {
                setBotConfig(cfg)
                if (cfg.client_company) setSelectedCompany(cfg.client_company)
              }}
              onNavigateToKnowledgeBase={() => setAppMode('knowledge_base')}
            />
          ) : stage === 'dialing' ? (
            <DialingView brief={currentBrief} onHangup={handleHangup} hangingUp={hangingUp} connected={telephonyConnected} />
          ) : stage === 'disposition' ? (
            loadingInsights && !insights ? (
              <PostCallWrappingView brief={currentBrief} />
            ) : insights ? (
              <DispositionPanel
                insights={insights}
                summaryPending={summaryPending}
                onNewCall={handleNewCall}
              />
            ) : (
              <div className="disposition-loading-card">
                <h2 className="brief-heading" style={{ fontSize: 18, color: 'var(--amber)' }}>
                  Call Saved
                </h2>
                <p className="hint" style={{ maxWidth: 360, marginTop: 8, marginBottom: 20 }}>
                  Couldn't load full details right now. The call record is saved — check the history sidebar in a moment.
                </p>
                <button className="btn-outline" onClick={handleNewCall}>
                  Start another call
                </button>
              </div>
            )
          ) : (
            /* ── On the line ────────────────────────── */
            <>
              {currentBrief && (
                <div className="call-meta">
                  <span className="call-item-led">
                    <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', background: 'var(--indigo)', boxShadow: '0 0 8px var(--indigo)' }} />
                  </span>
                  <span className="call-meta-name">{currentBrief.lead_name}</span>
                  <span className="call-meta-sep">·</span>
                  <span className="call-meta-num">{currentBrief.company_name}</span>
                  {currentBrief.phone_number && (
                    <>
                      <span className="call-meta-sep">·</span>
                      <span className="call-meta-num">{currentBrief.phone_number}</span>
                    </>
                  )}
                </div>
              )}

              <div className={`viz-card state-${agentState}`}>
                <div className="viz-bot-wrap">
                  <div className={`viz-bot-ring state-${agentState}`}>
                    {isConnected ? (
                      <VoiceVisualizer
                        participantType="bot"
                        backgroundColor="transparent"
                        barColor={botBarColor}
                        barCount={22}
                        barGap={4}
                        barWidth={5}
                        barMaxHeight={72}
                        barLineCap="round"
                        barOrigin="center"
                      />
                    ) : (
                      <IdleBars count={22} />
                    )}
                  </div>
                  <span className="viz-bot-label">Assistant</span>
                </div>

                <div className="status-row">
                  <span className={`status-dot state-${agentState}`} />
                  <span className="status-text">{statusMap[agentState]}</span>
                  {toolActive && (
                    <span className="tool-chip">
                      <WrenchIcon />
                      {toolName}
                    </span>
                  )}
                </div>

                <div className="viz-user-row">
                  <span className="viz-user-label">You</span>
                  {isConnected ? (
                    <VoiceVisualizer
                      participantType="local"
                      backgroundColor="transparent"
                      barColor="#5fb8ab"
                      barCount={16}
                      barGap={3}
                      barWidth={3}
                      barMaxHeight={22}
                      barLineCap="round"
                      barOrigin="center"
                    />
                  ) : (
                    <IdleBars count={16} height={4} />
                  )}
                </div>
              </div>

              <PipecatClientMicToggle disabled={!isConnected}>
                {({ disabled, isMicEnabled, onClick }) => (
                  <button className={`mic-btn ${isMicEnabled ? 'on' : 'off'}`} onClick={onClick} disabled={disabled}>
                    {isMicEnabled ? <MicOnIcon /> : <MicOffIcon />}
                    {isMicEnabled ? 'Microphone On' : 'Microphone Muted'}
                  </button>
                )}
              </PipecatClientMicToggle>

              {transcript.length > 0 && (
                <section className="transcript">
                  <div className="transcript-label">Live transcript</div>
                  <div className="transcript-body" ref={transcriptContainerRef} onScroll={handleTranscriptScroll}>
                    {transcript.map((msg, i) => {
                      const isUser = msg.role === 'user'
                      return (
                        <div key={`${msg.timestamp}-${i}`} className={`turn ${isUser ? 'user' : 'bot'}`}>
                          <span className="turn-role">{isUser ? 'You' : 'AI'}</span>
                          <span className="turn-text">{msg.content}</span>
                        </div>
                      )
                    })}
                    <div ref={transcriptEndRef} />
                  </div>
                </section>
              )}
            </>
          )}
        </main>
      </div>
    </div>
  )
}

// ── Dialing view (real Ozonetel call, no browser transport) ────────────────

function DialingView({
  brief,
  onHangup,
  hangingUp,
  connected,
}: {
  brief: LeadBrief | null
  onHangup: () => void
  hangingUp: boolean
  connected?: boolean
}) {
  return (
    <div className="dialing-view">
      <div className="dialing-ring">
        <PhoneRingIcon />
      </div>
      <h1 className="brief-heading">
        {connected
          ? `Connected · In progress`
          : `Calling ${brief?.phone_number || 'the lead'}…`}
      </h1>
      <p className="hint" style={{ maxWidth: 380 }}>
        {connected
          ? 'The agent is currently talking directly with the lead over the phone line.'
          : 'Vobiz is placing the call. Once answered, the agent talks directly over the phone line.'}
      </p>
      {brief && (
        <div className="call-meta">
          <span className="call-item-led">
            <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', background: connected ? '#10b981' : 'var(--indigo)', boxShadow: connected ? '0 0 8px #10b981' : '0 0 8px var(--indigo)' }} />
          </span>
          <span className="call-meta-name">{brief.lead_name}</span>
          <span className="call-meta-sep">·</span>
          <span className="call-meta-num">{brief.company_name}</span>
          {brief.phone_number && (
            <>
              <span className="call-meta-sep">·</span>
              <span className="call-meta-num">{brief.phone_number}</span>
            </>
          )}
        </div>
      )}
      <button className="btn-outline" onClick={onHangup} disabled={hangingUp}>
        {hangingUp ? (
          <>
            <SpinnerIcon />
            Hanging up…
          </>
        ) : (
          <>
            <PhoneOffIcon />
            Hang up
          </>
        )}
      </button>
    </div>
  )
}

function PostCallWrappingView({ brief }: { brief: LeadBrief | null }) {
  return (
    <div className="disposition-loading-card">
      <div className="disposition-loading-ring">
        <SpinnerIcon />
      </div>
      <h2 className="brief-heading" style={{ fontSize: 20, marginBottom: 4 }}>
        Wrapping up call…
      </h2>
      <p className="hint" style={{ maxWidth: 360, marginBottom: 12 }}>
        Saving transcript and generating AI call insights. This will take just a moment.
      </p>
      {brief && (
        <div className="call-meta">
          <span className="call-item-led">
            <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', background: 'var(--indigo)', boxShadow: '0 0 8px var(--indigo)' }} />
          </span>
          <span className="call-meta-name">{brief.lead_name}</span>
          <span className="call-meta-sep">·</span>
          <span className="call-meta-num">{brief.company_name}</span>
        </div>
      )}
    </div>
  )
}

// ── Historical call view ────────────────────────────────────────────────────

function HistoricalView({
  callId,
  insights,
  loading,
  error,
  onBack,
  onRetry,
}: {
  callId: string | null
  insights: CallInsights | null
  loading: boolean
  error: string | null
  onBack: () => void
  onRetry: () => void
}) {
  return (
    <div className="history-view">
      <div className="history-head">
        <button className="back-btn" onClick={onBack}>
          <ChevronLeftIcon />
          Back to live
        </button>
        <span className="history-title">{callId}</span>
      </div>
      {loading ? (
        <div className="disposition-loading-card">
          <div className="disposition-loading-ring">
            <SpinnerIcon />
          </div>
          <h2 className="brief-heading" style={{ fontSize: 18, marginBottom: 4 }}>
            Loading call details…
          </h2>
          <p className="hint">Fetching transcript and AI summary from server.</p>
        </div>
      ) : insights ? (
        <DispositionPanel insights={insights} summaryPending={insights.summary_pending} onNewCall={onBack} />
      ) : (
        <div className="disposition-loading-card">
          <h2 className="brief-heading" style={{ fontSize: 18, color: 'var(--amber)' }}>
            Call Insights Unavailable
          </h2>
          <p className="hint" style={{ maxWidth: 360, marginTop: 8, marginBottom: 20 }}>
            {error || "Could not load details for this call."}
          </p>
          <div style={{ display: 'flex', gap: 12 }}>
            <button className="btn-outline" onClick={onRetry}>
              Retry
            </button>
            <button className="btn-outline" onClick={onBack}>
              Back to Dashboard
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

// ── Stage step chip ──────────────────────────────────────────────────────────

function StageStep({ label, active, done }: { label: string; active: boolean; done: boolean }) {
  return (
    <span className={`stage-step ${active ? 'active' : ''} ${done ? 'done' : ''}`}>{label}</span>
  )
}

// ── Small components ──────────────────────────────────────────────────────────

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

function IdleBars({ count = 12, height = 6 }: { count?: number; height?: number }) {
  return (
    <div className="idle-bars">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="idle-bar" style={{ height }} />
      ))}
    </div>
  )
}

// ── Icons ─────────────────────────────────────────────────────────────────────

function MenuIcon() {
  return (
    <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" viewBox="0 0 24 24">
      <line x1="3" y1="6" x2="21" y2="6" />
      <line x1="3" y1="12" x2="21" y2="12" />
      <line x1="3" y1="18" x2="21" y2="18" />
    </svg>
  )
}

function ChevronLeftIcon() {
  return (
    <svg width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24">
      <polyline points="15 18 9 12 15 6" />
    </svg>
  )
}

function PhoneRingIcon() {
  return (
    <svg width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24">
      <path d="M22 16.92v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.5 19.5 0 01-6-6 19.79 19.79 0 01-3.07-8.67A2 2 0 014.11 2h3a2 2 0 012 1.72 12.84 12.84 0 00.7 2.81 2 2 0 01-.45 2.11L8.09 9.91a16 16 0 006 6l1.27-1.27a2 2 0 012.11-.45 12.84 12.84 0 002.81.7A2 2 0 0122 16.92z" />
    </svg>
  )
}

function PhoneOffIcon() {
  return (
    <svg width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24">
      <path d="M10.68 13.31a16 16 0 003.41 2.6l1.27-1.27a2 2 0 012.11-.45 12.84 12.84 0 002.81.7 2 2 0 011.72 2v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 2 2 0 01-.35-.28M6.18 6.18A19.5 19.5 0 004.69 12a19.79 19.79 0 01-3.08 8.63A2 2 0 003.6 22.73h3a2 2 0 002-1.72 12.84 12.84 0 01.7-2.81 2 2 0 00-.45-2.11L7.91 15.09" />
      <line x1="23" y1="1" x2="1" y2="23" />
    </svg>
  )
}

function MicOnIcon() {
  return (
    <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24">
      <path d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z" />
      <path d="M19 10v2a7 7 0 01-14 0v-2" />
      <line x1="12" y1="19" x2="12" y2="23" />
      <line x1="8" y1="23" x2="16" y2="23" />
    </svg>
  )
}

function MicOffIcon() {
  return (
    <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24">
      <line x1="1" y1="1" x2="23" y2="23" />
      <path d="M9 9v3a3 3 0 005.12 2.12M15 9.34V4a3 3 0 00-5.94-.6" />
      <path d="M17 16.95A7 7 0 015 12v-2m14 0v2a7 7 0 01-.11 1.23" />
      <line x1="12" y1="19" x2="12" y2="23" />
      <line x1="8" y1="23" x2="16" y2="23" />
    </svg>
  )
}

function WrenchIcon() {
  return (
    <svg width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24">
      <path d="M14.7 6.3a1 1 0 000 1.4l1.6 1.6a1 1 0 001.4 0l3.77-3.77a6 6 0 01-7.94 7.94l-6.91 6.91a2.12 2.12 0 01-3-3l6.91-6.91a6 6 0 017.94-7.94l-3.76 3.76z" />
    </svg>
  )
}