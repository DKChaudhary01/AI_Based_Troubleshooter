import React, { useEffect, useRef, useState } from 'react'
import {
  X,
  Send,
  Bot,
  User,
  Loader2,
  Shield,
  Play,
  ThumbsUp,
  ThumbsDown,
  Sparkles,
  Pencil,
  Trash2,
  Mic,
  MicOff,
  Volume2,
  VolumeX,
  Monitor,
  Copy,
  ChevronRight,
} from 'lucide-react'
import {
  chatWithAssistant,
  getAssistantVisionContext,
  runAssistantAction,
  submitAssistantFeedback,
  submitAssistantResponseFeedback,
  synthesizeAssistantSpeech,
  transcribeAssistantAudio,
} from '../utils/api'
import { useApp } from '../utils/AppContext'
import {
  findPreferredSpeechVoice,
  getVoiceProfile,
  normalizeVoiceProfile,
  resolveVoiceProfileFromPrompt,
} from '../utils/voiceProfiles'

const CHAT_STORAGE_KEY = 'ctrl-you.assistant-chat.v2'
const LIVE_PREFS_STORAGE_KEY = 'ctrl-you.assistant-live.v2'
const CONTEXT_STOPWORDS = new Set([
  'a', 'an', 'and', 'are', 'be', 'can', 'could', 'did', 'do', 'for', 'from', 'have', 'help', 'how',
  'i', 'if', 'in', 'into', 'is', 'it', 'me', 'my', 'of', 'on', 'or', 'please', 'that', 'the', 'this',
  'to', 'what', 'when', 'with', 'you', 'your',
])

function getSpeechRecognitionCtor() {
  if (typeof window === 'undefined') return null
  return window.SpeechRecognition || window.webkitSpeechRecognition || null
}

function supportsMediaCapture() {
  return typeof window !== 'undefined'
    && Boolean(window.navigator?.mediaDevices?.getUserMedia)
    && typeof window.MediaRecorder !== 'undefined'
}

function defaultVoiceBars() {
  return [0.28, 0.44, 0.72, 0.5, 0.34]
}

function blobToDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onloadend = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Could not read the recorded audio.'))
    reader.readAsDataURL(blob)
  })
}

function isPermissionDeniedError(error) {
  const text = String(error?.message || error?.error || error || '').trim().toLowerCase()
  return (
    text.includes('permission denied')
    || text.includes('notallowederror')
    || text.includes('not-allowed')
    || text.includes('service-not-allowed')
    || text.includes('permissiondismissederror')
  )
}

function describeVoiceError(error) {
  const raw = String(error?.message || error?.error || error || '').trim()
  const normalized = raw.toLowerCase()

  if (!normalized) {
    return 'Voice input is not available right now.'
  }

  if (normalized.includes('permission denied') || normalized.includes('notallowederror') || normalized.includes('not-allowed')) {
    return 'Microphone permission was denied. Allow mic access for Ctrl + You, then try again.'
  }

  if (normalized.includes('service-not-allowed')) {
    return 'Live speech recognition is blocked in this desktop environment right now.'
  }

  if (normalized.includes('audio-capture')) {
    return 'No working microphone was available for voice input.'
  }

  if (normalized.includes('network')) {
    return 'Speech recognition could not reach the voice service right now.'
  }

  if (normalized.includes('no-speech')) {
    return 'I did not hear anything that time. Try again a little closer to the mic.'
  }

  return raw
}

function shouldAutoRunResponse(data) {
  return Boolean(data?.auto_run) && Array.isArray(data?.actions) && data.actions.length === 1
}

function buildMessageId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
}

function createMessage(overrides = {}) {
  return {
    id: buildMessageId(),
    role: 'assistant',
    text: '',
    provider: 'local',
    actions: [],
    manualSteps: [],
    issueSignature: 'general_support',
    systemSummary: null,
    feedbackEnabled: false,
    issueText: '',
    responseActionKeys: [],
    responseFeedbackGiven: false,
    ...overrides,
  }
}

function createWelcomeMessage() {
  return createMessage({
    role: 'assistant',
    text: 'Tell me what is wrong or what you want the PC to do. I will try the safest local fix first, then open the right settings or site if needed, and finally fall back to fuller manual steps.',
    provider: 'local',
    issueSignature: 'assistant_overview',
  })
}

function defaultMessages() {
  return [createWelcomeMessage()]
}

function normalizeStoredMessage(message) {
  if (!message || typeof message !== 'object') return null

  return createMessage({
    id: typeof message.id === 'string' ? message.id : buildMessageId(),
    role: message.role === 'user' ? 'user' : 'assistant',
    text: typeof message.text === 'string' ? message.text : '',
    provider: typeof message.provider === 'string' ? message.provider : 'local',
    actions: Array.isArray(message.actions) ? message.actions : [],
    manualSteps: Array.isArray(message.manualSteps) ? message.manualSteps : [],
    issueSignature: typeof message.issueSignature === 'string' ? message.issueSignature : 'general_support',
    systemSummary: message.systemSummary && typeof message.systemSummary === 'object' ? message.systemSummary : null,
    feedbackEnabled: Boolean(message.feedbackEnabled),
    issueText: typeof message.issueText === 'string' ? message.issueText : '',
    responseActionKeys: Array.isArray(message.responseActionKeys)
      ? message.responseActionKeys
      : Array.isArray(message.responseActionIds)
        ? message.responseActionIds
        : [],
    responseFeedbackGiven: Boolean(message.responseFeedbackGiven),
  })
}

function readStoredMessages() {
  if (typeof window === 'undefined') return defaultMessages()

  try {
    const raw = window.localStorage.getItem(CHAT_STORAGE_KEY)
    if (!raw) return defaultMessages()

    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed) || parsed.length === 0) return defaultMessages()

    const normalized = parsed.map(normalizeStoredMessage).filter(Boolean)
    return normalized.length > 0 ? normalized : defaultMessages()
  } catch {
    return defaultMessages()
  }
}

function readStoredLivePrefs() {
  if (typeof window === 'undefined') {
    return { liveMode: false, voiceRepliesEnabled: false, panelExpanded: false }
  }

  try {
    const raw = window.localStorage.getItem(LIVE_PREFS_STORAGE_KEY)
    if (!raw) return { liveMode: false, voiceRepliesEnabled: false, panelExpanded: false }
    const parsed = JSON.parse(raw)
    return {
      liveMode: Boolean(parsed?.liveMode),
      voiceRepliesEnabled: Boolean(parsed?.voiceRepliesEnabled),
      panelExpanded: parsed?.panelExpanded !== false,
    }
  } catch {
    return { liveMode: false, voiceRepliesEnabled: false, panelExpanded: false }
  }
}

function sortValue(value) {
  if (Array.isArray(value)) {
    return value.map(sortValue)
  }

  if (value && typeof value === 'object') {
    return Object.keys(value).sort().reduce((acc, key) => {
      acc[key] = sortValue(value[key])
      return acc
    }, {})
  }

  return value
}

function actionKey(action) {
  return JSON.stringify(sortValue({
    id: action?.id || '',
    params: action?.params || {},
  }))
}

function applyFeedbackToAction(action, worked) {
  const successCount = Number(action?.success_count || 0) + (worked ? 1 : 0)
  const failureCount = Number(action?.failure_count || 0) + (worked ? 0 : 1)
  const total = successCount + failureCount

  return {
    ...action,
    success_count: successCount,
    failure_count: failureCount,
    score: total > 0 ? successCount / total : 0.5,
  }
}

function compactText(text, limit = 180) {
  const value = String(text || '').replace(/\s+/g, ' ').trim()
  if (value.length <= limit) return value
  return `${value.slice(0, limit - 1)}...`
}

function sanitizeTextForSpeech(text) {
  return String(text || '')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/gi, '$1')
    .replace(/https?:\/\/\S+/gi, '')
    .replace(/\b[A-Za-z]:\\[^\s]+/g, '')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\|/g, ', ')
    .replace(/\s{2,}/g, ' ')
    .replace(/([a-z])([A-Z])/g, '$1, $2')
    .trim()
}

function tokenizeForRecall(text) {
  return compactText(text, 800)
    .toLowerCase()
    .replace(/[^a-z0-9\s]+/g, ' ')
    .split(/\s+/)
    .filter((token) => token.length > 2 && !CONTEXT_STOPWORDS.has(token))
}

function relevanceScore(questionTokens, text) {
  if (!questionTokens.length) return 0
  const textTokens = new Set(tokenizeForRecall(text))
  if (!textTokens.size) return 0
  let hits = 0
  questionTokens.forEach((token) => {
    if (textTokens.has(token)) hits += 1
  })
  return hits / Math.max(questionTokens.length, 1)
}

function isScreenVisibilityQuestion(text) {
  const value = String(text || '').trim().toLowerCase()
  if (!value) return false

  return (
    /\bcan you see(?: my)? (?:screen|window|display)\b/.test(value)
    || /\bcan you read(?: my)? (?:screen|window|display)\b/.test(value)
    || /\bwhat do you see on(?: my)? (?:screen|window|display)\b/.test(value)
    || /\bdo you see(?: my)? (?:screen|window|display)\b/.test(value)
  )
}

function contextLine(context, prefix) {
  const match = String(context || '')
    .split('\n')
    .map((line) => line.trim())
    .find((line) => line.startsWith(prefix))

  return match ? match.slice(prefix.length).trim() : ''
}

function buildConversationContext(messages, currentAnalysis, question) {
  const parts = []

  if (currentAnalysis?.errorMessage) {
    parts.push([
      'Current guided issue context:',
      `${currentAnalysis.language || 'unknown language'} | ${currentAnalysis.severity || 'unknown severity'} | ${currentAnalysis.errorMessage}`,
    ].join('\n'))
  }

  const usableMessages = messages.filter((message) => message?.text?.trim())
  const recent = usableMessages.slice(-8)
  if (recent.length > 0) {
    parts.push(`Recent chat memory:\n${recent.map((message) => `${message.role}: ${compactText(message.text)}`).join('\n')}`)
  }

  const questionTokens = tokenizeForRecall(question)
  const recentIds = new Set(recent.map((message) => message.id))
  const recalled = usableMessages
    .filter((message) => !recentIds.has(message.id))
    .map((message) => ({ message, score: relevanceScore(questionTokens, message.text) }))
    .filter((entry) => entry.score >= 0.25)
    .sort((left, right) => right.score - left.score)
    .slice(0, 4)

  if (recalled.length > 0) {
    parts.push(`Earlier related chat memory:\n${recalled.map((entry) => `${entry.message.role}: ${compactText(entry.message.text)}`).join('\n')}`)
  }

  return {
    context: parts.join('\n\n'),
    recalledCount: recalled.length,
  }
}

function getClipboardText(message) {
  if (message.role === 'assistant' && message.issueText) {
    return `User: ${message.issueText}\nAssistant: ${message.text}`
  }
  return message.text
}

function ActionCard({ action, issueSignature, onRun, running, onFeedback, showRun = true, showFeedback = false }) {
  return (
    <div className="rounded-lg border border-[#1E2433] bg-[#10141D] p-3 space-y-2">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-xs font-semibold text-[#E8ECF4]">{action.label}</div>
          <div className="text-[11px] text-[#8892A4] mt-1 leading-relaxed">{action.summary}</div>
          <div className="text-[10px] text-[#4A5568] mt-2 font-mono">
            {(action.success_count || action.failure_count)
              ? `${action.success_count || 0} worked / ${action.failure_count || 0} failed`
              : 'No feedback yet'}
          </div>
        </div>
        <div className="text-[10px] font-mono px-2 py-1 rounded border border-[#1E2433] text-[#8892A4] bg-[#0B0E14] whitespace-nowrap">
          {Math.round((action.score || 0.5) * 100)}%
        </div>
      </div>

      <div className="flex items-center gap-2 flex-wrap text-[10px] font-mono">
        <span className={`px-2 py-1 rounded border ${action.risk === 'medium'
          ? 'border-[#FFD166]/30 text-[#FFD166] bg-[#FFD166]/10'
          : action.risk === 'low'
            ? 'border-[#3B82F6]/30 text-[#3B82F6] bg-[#3B82F6]/10'
            : 'border-[#06D6A0]/30 text-[#06D6A0] bg-[#06D6A0]/10'
          }`}
        >
          {action.risk} risk
        </span>
        <span className="px-2 py-1 rounded border border-[#A855F7]/30 text-[#A855F7] bg-[#A855F7]/10">
          {action.kind}
        </span>
        {action.requires_admin && (
          <span className="px-2 py-1 rounded border border-[#FF4D4D]/30 text-[#FF4D4D] bg-[#FF4D4D]/10">
            admin
          </span>
        )}
      </div>

      {showRun && (
        <div className="flex items-center gap-2 pt-1">
          <button
            onClick={() => onRun(issueSignature, action)}
            disabled={running}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/30 text-[#00F5D4] text-xs font-mono hover:bg-[#00F5D4]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {running ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
            {action.requires_admin ? 'Allow & Request Admin' : 'Allow & Run'}
          </button>
          <div className="text-[10px] text-[#4A5568] font-mono">Runs only after your click</div>
        </div>
      )}

      {showFeedback && onFeedback && (
        <div className="flex items-center gap-2 pt-1">
          <div className="text-[10px] text-[#4A5568] font-mono mr-1">Did this work?</div>
          <button
            onClick={() => onFeedback(issueSignature, action, true)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-[#06D6A0]/30 text-[#06D6A0] bg-[#06D6A0]/10 text-[10px] font-mono hover:bg-[#06D6A0]/20 transition-colors"
          >
            <ThumbsUp size={11} /> Worked
          </button>
          <button
            onClick={() => onFeedback(issueSignature, action, false)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-[#FF4D4D]/30 text-[#FF4D4D] bg-[#FF4D4D]/10 text-[10px] font-mono hover:bg-[#FF4D4D]/20 transition-colors"
          >
            <ThumbsDown size={11} /> Failed
          </button>
        </div>
      )}
    </div>
  )
}

export default function AIChat({ onClose, embedded = false, appSettings = {}, updateAppSettings = () => {} }) {
  const {
    assistantPreference,
    assistantStatus,
    checkAssistant,
    currentAnalysis,
    setAssistantPreference,
    showNotification,
  } = useApp()
  const storedLivePrefs = readStoredLivePrefs()
  const [messages, setMessages] = useState(() => readStoredMessages())
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [runningAction, setRunningAction] = useState('')
  const [liveMode, setLiveMode] = useState(storedLivePrefs.liveMode)
  const [voiceRepliesEnabled, setVoiceRepliesEnabled] = useState(storedLivePrefs.voiceRepliesEnabled)
  const [livePanelExpanded, setLivePanelExpanded] = useState(storedLivePrefs.panelExpanded)
  const [listening, setListening] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [screenSharing, setScreenSharing] = useState(false)
  const [speechSupported, setSpeechSupported] = useState(Boolean(getSpeechRecognitionCtor()))
  const [speechRecognitionHealthy, setSpeechRecognitionHealthy] = useState(true)
  const [mediaCaptureSupported, setMediaCaptureSupported] = useState(supportsMediaCapture())
  const [ttsSupported, setTtsSupported] = useState(typeof window !== 'undefined' && 'speechSynthesis' in window)
  const [voiceBusy, setVoiceBusy] = useState(false)
  const [voiceBars, setVoiceBars] = useState(defaultVoiceBars())
  const [interimTranscript, setInterimTranscript] = useState('')
  const [liveStatus, setLiveStatus] = useState('')
  const bottomRef = useRef(null)
  const messagesRef = useRef(messages)
  const loadingRef = useRef(false)
  const liveModeRef = useRef(liveMode)
  const voiceRepliesEnabledRef = useRef(voiceRepliesEnabled)
  const listeningRef = useRef(false)
  const assistantPreferenceRef = useRef(assistantPreference)
  const recognitionRef = useRef(null)
  const captureModeRef = useRef(null)
  const recognitionAutoSendRef = useRef(true)
  const liveRestartRef = useRef(false)
  const finalTranscriptRef = useRef('')
  const screenStreamRef = useRef(null)
  const screenPreviewRef = useRef(null)
  const liveListenTimerRef = useRef(null)
  const voiceSendTimerRef = useRef(null)
  const micStreamRef = useRef(null)
  const mediaRecorderRef = useRef(null)
  const recordedChunksRef = useRef([])
  const analyserContextRef = useRef(null)
  const analyserRef = useRef(null)
  const analyserDataRef = useRef(null)
  const analyserFrameRef = useRef(null)
  const speechAudioRef = useRef(null)
  const speechRequestRef = useRef(0)
  const micLevelRef = useRef(0)
  const backendAutoStopTimerRef = useRef(null)
  const backendLastVoiceAtRef = useRef(0)
  const backendRecordStartedAtRef = useRef(0)
  const backendDetectedSpeechRef = useRef(false)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading, interimTranscript])

  useEffect(() => {
    messagesRef.current = messages
  }, [messages])

  useEffect(() => {
    loadingRef.current = loading
  }, [loading])

  useEffect(() => {
    liveModeRef.current = liveMode
  }, [liveMode])

  useEffect(() => {
    voiceRepliesEnabledRef.current = voiceRepliesEnabled
  }, [voiceRepliesEnabled])

  useEffect(() => {
    assistantPreferenceRef.current = assistantPreference
  }, [assistantPreference])

  useEffect(() => {
    checkAssistant()
  }, [checkAssistant])

  useEffect(() => {
    if (typeof window === 'undefined') return

    try {
      window.localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(messages))
    } catch {
      // Ignore storage errors and keep chat usable.
    }
  }, [messages])

  useEffect(() => {
    if (typeof window === 'undefined') return

    try {
      window.localStorage.setItem(LIVE_PREFS_STORAGE_KEY, JSON.stringify({
        liveMode,
        voiceRepliesEnabled,
        panelExpanded: livePanelExpanded,
      }))
    } catch {
      // Ignore storage errors and keep live controls usable.
    }
  }, [liveMode, voiceRepliesEnabled, livePanelExpanded])

  useEffect(() => {
    if (typeof window === 'undefined') return
    setSpeechSupported(Boolean(getSpeechRecognitionCtor()))
    setMediaCaptureSupported(supportsMediaCapture())
    setTtsSupported('speechSynthesis' in window)
  }, [])

  useEffect(() => {
    if (!screenSharing) return
    const video = screenPreviewRef.current
    const stream = screenStreamRef.current
    if (!video || !stream) return
    video.srcObject = stream
    video.muted = true
    video.playsInline = true
    video.play().catch(() => {})
  }, [screenSharing])

  useEffect(() => {
    return () => {
      if (liveListenTimerRef.current) {
        window.clearTimeout(liveListenTimerRef.current)
      }
      if (voiceSendTimerRef.current) {
        window.clearTimeout(voiceSendTimerRef.current)
      }
      if (backendAutoStopTimerRef.current) {
        window.clearInterval(backendAutoStopTimerRef.current)
      }
      liveRestartRef.current = false
      captureModeRef.current = null
      try {
        recognitionRef.current?.abort?.()
      } catch {
        // Ignore abort failures during teardown.
      }
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel()
      }
      if (speechAudioRef.current) {
        speechAudioRef.current.pause()
        speechAudioRef.current = null
      }
      if (analyserFrameRef.current) {
        window.cancelAnimationFrame(analyserFrameRef.current)
      }
      if (analyserContextRef.current) {
        analyserContextRef.current.close().catch(() => {})
      }
      const micStream = micStreamRef.current
      if (micStream) {
        micStream.getTracks().forEach((track) => track.stop())
      }
      const stream = screenStreamRef.current
      if (stream) {
        stream.getTracks().forEach((track) => track.stop())
      }
    }
  }, [])

  const availableProviders = assistantStatus.providers || {}
  const activeAssistantProvider = assistantPreference === 'auto'
    ? (assistantStatus.provider || 'local')
    : assistantPreference
  const selectedProviderStatus = assistantPreference === 'auto'
    ? (availableProviders[assistantStatus.provider] || assistantStatus)
    : (availableProviders[assistantPreference] || assistantStatus)
  const selectedVoiceProfile = normalizeVoiceProfile(appSettings?.voiceProfile)
  const openAiVoiceAvailable = Boolean(availableProviders.openai?.available || assistantStatus.provider === 'openai')
  const browserVoiceMode = speechSupported && speechRecognitionHealthy
  const backendVoiceMode = openAiVoiceAvailable && mediaCaptureSupported
  const effectiveVoiceMode = backendVoiceMode ? 'backend' : browserVoiceMode ? 'browser' : 'none'

  function resetVoiceBars() {
    setVoiceBars(defaultVoiceBars())
  }

  async function stopMicMonitoring() {
    stopBackendAutoStop()
    if (analyserFrameRef.current) {
      window.cancelAnimationFrame(analyserFrameRef.current)
      analyserFrameRef.current = null
    }
    if (analyserContextRef.current) {
      await analyserContextRef.current.close().catch(() => {})
      analyserContextRef.current = null
    }
    analyserRef.current = null
    analyserDataRef.current = null
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((track) => track.stop())
      micStreamRef.current = null
    }
    resetVoiceBars()
  }

  function beginMicVisualization(stream) {
    if (typeof window === 'undefined') return
    const AudioContextCtor = window.AudioContext || window.webkitAudioContext
    if (!AudioContextCtor) return

    if (analyserFrameRef.current) {
      window.cancelAnimationFrame(analyserFrameRef.current)
    }

    const context = new AudioContextCtor()
    const analyser = context.createAnalyser()
    analyser.fftSize = 64
    analyser.smoothingTimeConstant = 0.82

    const source = context.createMediaStreamSource(stream)
    source.connect(analyser)

    const data = new Uint8Array(analyser.frequencyBinCount)
    analyserContextRef.current = context
    analyserRef.current = analyser
    analyserDataRef.current = data

    const tick = () => {
      if (!analyserRef.current || !analyserDataRef.current) return
      analyserRef.current.getByteFrequencyData(analyserDataRef.current)
      const binsPerBar = Math.max(1, Math.floor(analyserDataRef.current.length / 5))
      const nextBars = Array.from({ length: 5 }, (_, index) => {
        const start = index * binsPerBar
        const slice = analyserDataRef.current.slice(start, start + binsPerBar)
        const total = slice.reduce((sum, value) => sum + value, 0)
        const average = slice.length ? total / slice.length : 0
        return Math.max(0.18, Math.min(1, average / 180))
      })
      micLevelRef.current = analyserDataRef.current.length
        ? analyserDataRef.current.reduce((sum, value) => sum + value, 0) / (analyserDataRef.current.length * 255)
        : 0
      setVoiceBars(nextBars)
      analyserFrameRef.current = window.requestAnimationFrame(tick)
    }

    analyserFrameRef.current = window.requestAnimationFrame(tick)
  }

  async function ensureMicStream() {
    if (micStreamRef.current) return micStreamRef.current
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    micStreamRef.current = stream
    beginMicVisualization(stream)
    return stream
  }

  function stopSpeaking() {
    speechRequestRef.current += 1
    if (speechAudioRef.current) {
      speechAudioRef.current.pause()
      speechAudioRef.current.currentTime = 0
      speechAudioRef.current = null
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    setSpeaking(false)
  }

  function stopBackendAutoStop() {
    if (backendAutoStopTimerRef.current) {
      window.clearInterval(backendAutoStopTimerRef.current)
      backendAutoStopTimerRef.current = null
    }
    backendLastVoiceAtRef.current = 0
    backendRecordStartedAtRef.current = 0
    backendDetectedSpeechRef.current = false
  }

  function startBackendAutoStop(recorder) {
    stopBackendAutoStop()
    backendRecordStartedAtRef.current = Date.now()
    backendLastVoiceAtRef.current = Date.now()
    backendDetectedSpeechRef.current = false

    backendAutoStopTimerRef.current = window.setInterval(() => {
      if (!recorder || recorder.state !== 'recording') {
        stopBackendAutoStop()
        return
      }

      const now = Date.now()
      const elapsed = now - backendRecordStartedAtRef.current
      const level = micLevelRef.current || 0

      if (level >= 0.09) {
        backendDetectedSpeechRef.current = true
        backendLastVoiceAtRef.current = now
      }

      if (!backendDetectedSpeechRef.current && elapsed > 7000) {
        stopBackendAutoStop()
        recorder.stop()
        return
      }

      if (backendDetectedSpeechRef.current && now - backendLastVoiceAtRef.current > 1200 && elapsed > 750) {
        stopBackendAutoStop()
        recorder.stop()
        return
      }

      if (elapsed > 16000) {
        stopBackendAutoStop()
        recorder.stop()
      }
    }, 180)
  }

  function clearVoiceSendTimer() {
    if (!voiceSendTimerRef.current) return
    window.clearTimeout(voiceSendTimerRef.current)
    voiceSendTimerRef.current = null
  }

  function scheduleVoiceSend(transcript) {
    clearVoiceSendTimer()
    const heardText = String(transcript || '').trim()
    if (!heardText) return

    setInput(heardText)
    setLiveStatus(`Heard: "${compactText(heardText, 90)}". Sending now...`)
    voiceSendTimerRef.current = window.setTimeout(() => {
      voiceSendTimerRef.current = null
      void sendQuestion(heardText, { fromVoice: true })
    }, 420)
  }

  function scheduleLiveListening(delay = 500) {
    if (!liveModeRef.current || loadingRef.current || listeningRef.current || effectiveVoiceMode === 'none') return
    if (liveListenTimerRef.current) {
      window.clearTimeout(liveListenTimerRef.current)
    }
    liveListenTimerRef.current = window.setTimeout(() => {
      if (!liveModeRef.current || loadingRef.current || listeningRef.current) return
      void startListening({ autoSend: true, keepLive: true, showErrors: false })
    }, delay)
  }

  async function speakReply(text) {
    if (!voiceRepliesEnabledRef.current) {
      if (liveModeRef.current) {
        scheduleLiveListening(450)
      }
      return
    }

    const requestId = speechRequestRef.current + 1
    speechRequestRef.current = requestId
    if (speechAudioRef.current) {
      speechAudioRef.current.pause()
      speechAudioRef.current.currentTime = 0
      speechAudioRef.current = null
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }

    const message = compactText(sanitizeTextForSpeech(text), 1600)
    if (!message) {
      if (liveModeRef.current) {
        scheduleLiveListening(450)
      }
      return
    }

    const voiceProfile = getVoiceProfile(selectedVoiceProfile)
    const browserVoices = typeof window !== 'undefined' && 'speechSynthesis' in window
      ? (window.speechSynthesis.getVoices?.() || [])
      : []
    const preferredBrowserVoice = findPreferredSpeechVoice(browserVoices, selectedVoiceProfile)
    const fallbackBrowserVoice = preferredBrowserVoice || findPreferredSpeechVoice(browserVoices, 'soft_english')
    const shouldPreferBrowserVoice = Boolean(fallbackBrowserVoice) && voiceProfile.preferBrowser

    if (openAiVoiceAvailable && !shouldPreferBrowserVoice) {
      try {
        setSpeaking(true)
        const speech = await synthesizeAssistantSpeech(message, {
          provider: 'openai',
          voiceProfile: selectedVoiceProfile,
        })
        if (requestId !== speechRequestRef.current) {
          setSpeaking(false)
          return
        }
        const audio = new Audio(speech.audio_data)
        speechAudioRef.current = audio
        audio.onended = () => {
          if (speechAudioRef.current === audio && requestId === speechRequestRef.current) {
            speechAudioRef.current = null
          }
          if (requestId !== speechRequestRef.current) return
          setSpeaking(false)
          if (liveModeRef.current) {
            scheduleLiveListening(450)
          }
        }
        audio.onerror = () => {
          if (speechAudioRef.current === audio && requestId === speechRequestRef.current) {
            speechAudioRef.current = null
          }
          if (requestId !== speechRequestRef.current) return
          setSpeaking(false)
          if (liveModeRef.current) {
            scheduleLiveListening(450)
          }
        }
        await audio.play()
        return
      } catch (error) {
        setLiveStatus('OpenAI voice reply is unavailable right now, so I switched to local speech.')
      }
    }

    if (!ttsSupported || typeof window === 'undefined') {
      setSpeaking(false)
      if (liveModeRef.current) {
        scheduleLiveListening(450)
      }
      return
    }

    const utterance = new SpeechSynthesisUtterance(message)
    if (fallbackBrowserVoice) {
      utterance.voice = fallbackBrowserVoice
      if (fallbackBrowserVoice.lang) {
        utterance.lang = fallbackBrowserVoice.lang
      }
    }
    utterance.rate = voiceProfile.rate
    utterance.pitch = voiceProfile.pitch
    utterance.onstart = () => {
      if (requestId !== speechRequestRef.current) {
        window.speechSynthesis.cancel()
        return
      }
      setSpeaking(true)
    }
    utterance.onend = () => {
      if (requestId !== speechRequestRef.current) return
      setSpeaking(false)
      if (liveModeRef.current) {
        scheduleLiveListening(450)
      }
    }
    utterance.onerror = () => {
      if (requestId !== speechRequestRef.current) return
      setSpeaking(false)
      if (liveModeRef.current) {
        scheduleLiveListening(450)
      }
    }

    window.speechSynthesis.speak(utterance)
  }

  function ensureRecognition() {
    const RecognitionCtor = getSpeechRecognitionCtor()
    if (!RecognitionCtor) return null
    if (recognitionRef.current) return recognitionRef.current

    const recognition = new RecognitionCtor()
    recognition.lang = 'en-US'
    recognition.continuous = true
    recognition.interimResults = true
    recognition.maxAlternatives = 1

    recognition.onstart = () => {
      listeningRef.current = true
      setListening(true)
      captureModeRef.current = 'browser'
      setLiveStatus('Listening for your next instruction...')
    }

    recognition.onresult = (event) => {
      let finalText = finalTranscriptRef.current
      let interimText = ''

      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const transcript = event.results[index][0]?.transcript || ''
        if (event.results[index].isFinal) {
          finalText = `${finalText} ${transcript}`.trim()
        } else {
          interimText = `${interimText} ${transcript}`.trim()
        }
      }

      finalTranscriptRef.current = finalText
      setInterimTranscript(interimText)
      const heardSoFar = `${finalText} ${interimText}`.trim()
      if (heardSoFar) {
        setInput(heardSoFar)
      }
    }

    recognition.onerror = (event) => {
      listeningRef.current = false
      setListening(false)
      setInterimTranscript('')
      void stopMicMonitoring()
      if (!event?.error || event.error === 'aborted' || event.error === 'no-speech') return
      if (backendVoiceMode && !isPermissionDeniedError(event.error)) {
        setSpeechRecognitionHealthy(false)
      }
      const friendlyError = describeVoiceError(event.error)
      setLiveStatus(friendlyError)
      showNotification(friendlyError, 'error')
    }

    recognition.onend = () => {
      listeningRef.current = false
      setListening(false)
      const transcript = finalTranscriptRef.current.trim()
      const shouldAutoSend = recognitionAutoSendRef.current
      const keepLive = liveRestartRef.current
      captureModeRef.current = null
      finalTranscriptRef.current = ''
      setInterimTranscript('')
      void stopMicMonitoring()

      if (transcript) {
        setInput(transcript)
        if (shouldAutoSend) {
          scheduleVoiceSend(transcript)
          return
        }
        setLiveStatus(`Heard: "${compactText(transcript, 90)}". Press send when you are ready.`)
      } else if (keepLive && backendVoiceMode) {
        setSpeechRecognitionHealthy(false)
        void startListening({ autoSend: true, keepLive: true, showErrors: false, forceBackend: true })
        return
      }

      if (keepLive && liveModeRef.current) {
        scheduleLiveListening(500)
      }
    }

    recognitionRef.current = recognition
    return recognition
  }

  async function startListening({ autoSend = true, keepLive = true, showErrors = true, forceBackend = false } = {}) {
    if (listeningRef.current) return

    if (liveListenTimerRef.current) {
      window.clearTimeout(liveListenTimerRef.current)
    }

    clearVoiceSendTimer()
    stopSpeaking()
    finalTranscriptRef.current = ''
    setInterimTranscript('')
    recognitionAutoSendRef.current = autoSend
    liveRestartRef.current = keepLive
    const voiceMode = forceBackend ? 'backend' : (backendVoiceMode ? 'backend' : browserVoiceMode ? 'browser' : 'none')

    if (voiceMode === 'browser') {
      const recognition = ensureRecognition()
      if (!recognition) {
        if (showErrors) {
          showNotification('Voice input is not available in this desktop environment.', 'error')
        }
        return
      }

      try {
        recognition.start()
      } catch (error) {
        if (backendVoiceMode && !isPermissionDeniedError(error)) {
          setSpeechRecognitionHealthy(false)
          await stopMicMonitoring()
          await startListening({ autoSend, keepLive, showErrors, forceBackend: true })
          return
        }
        if (showErrors) {
          const friendlyError = describeVoiceError(error)
          setLiveStatus(friendlyError)
          showNotification(friendlyError, 'error')
        }
      }
      return
    }

    if (voiceMode !== 'backend') {
      if (showErrors) {
        showNotification('Voice input is not available in this desktop environment.', 'error')
      }
      return
    }

    try {
      const stream = await ensureMicStream()
      const preferredMimeType = window.MediaRecorder.isTypeSupported?.('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : 'audio/webm'
      const recorder = new window.MediaRecorder(stream, preferredMimeType ? { mimeType: preferredMimeType } : undefined)
      recordedChunksRef.current = []
      mediaRecorderRef.current = recorder

      recorder.ondataavailable = (event) => {
        if (event.data?.size) {
          recordedChunksRef.current.push(event.data)
        }
      }

      recorder.onerror = () => {
        listeningRef.current = false
        setListening(false)
        captureModeRef.current = null
        void stopMicMonitoring()
        showNotification('Audio capture failed before transcription could start.', 'error')
      }

      recorder.onstart = () => {
        listeningRef.current = true
        setListening(true)
        captureModeRef.current = 'backend'
        setLiveStatus('Listening. Tap the mic again when you finish speaking, then I will transcribe it.')
      }

      recorder.onstop = async () => {
        listeningRef.current = false
        setListening(false)
        captureModeRef.current = null
        setVoiceBusy(true)
        setLiveStatus('Transcribing your voice...')

        const chunks = recordedChunksRef.current
        recordedChunksRef.current = []
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
        await stopMicMonitoring()

        try {
          const audioData = await blobToDataUrl(blob)
          const result = await transcribeAssistantAudio(audioData, { provider: openAiVoiceAvailable ? 'openai' : assistantPreferenceRef.current })
          const transcript = String(result.transcript || '').trim()
          if (!transcript) {
            throw new Error('No speech was recognized from that recording.')
          }

          setInput(transcript)
          if (recognitionAutoSendRef.current) {
            scheduleVoiceSend(transcript)
          } else {
            setLiveStatus(`Heard: "${compactText(transcript, 90)}". Press send when you are ready.`)
          }
        } catch (error) {
          showNotification(error.message || 'Voice transcription failed.', 'error')
          setLiveStatus('Voice capture is ready again when you want to retry.')
        } finally {
          setVoiceBusy(false)
        }
      }

      recorder.start()
      if (autoSend || keepLive) {
        startBackendAutoStop(recorder)
        setLiveStatus('Listening. I will transcribe the moment you pause naturally.')
      }
    } catch (error) {
      await stopMicMonitoring()
      if (showErrors) {
        const friendlyError = describeVoiceError(error)
        setLiveStatus(friendlyError)
        showNotification(friendlyError, 'error')
      }
    }
  }

  function stopListening({ keepLive = false } = {}) {
    liveRestartRef.current = keepLive
    recognitionAutoSendRef.current = false
    clearVoiceSendTimer()
    if (captureModeRef.current === 'backend') {
      try {
        mediaRecorderRef.current?.stop?.()
      } catch {
        // Ignore repeated stop calls.
      }
      return
    }
    try {
      recognitionRef.current?.stop?.()
    } catch {
      // Ignore repeated stop calls.
    }
  }

  async function startScreenShare() {
    if (!navigator.mediaDevices?.getDisplayMedia) {
      showNotification('Screen sharing is not available in this desktop environment.', 'error')
      return
    }

    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: 4 },
        audio: false,
      })
      const track = stream.getVideoTracks()[0]
      if (track) {
        track.addEventListener('ended', () => {
          stopScreenShare({ silent: true })
          setLiveStatus('Screen sharing ended.')
        })
      }
      screenStreamRef.current = stream
      setScreenSharing(true)
      setLiveStatus('Sharing the current screen or window. A fresh frame is used whenever you send or speak.')
      showNotification('Screen or window sharing is on for live assist.')
    } catch {
      showNotification('Screen sharing was cancelled or blocked.', 'error')
    }
  }

  function stopScreenShare({ silent = false } = {}) {
    const stream = screenStreamRef.current
    if (stream) {
      stream.getTracks().forEach((track) => track.stop())
    }
    screenStreamRef.current = null
    setScreenSharing(false)
    const video = screenPreviewRef.current
    if (video) {
      video.srcObject = null
    }
    if (!silent) {
      showNotification('Stopped screen sharing.')
    }
  }

  async function captureSharedFrame() {
    const video = screenPreviewRef.current
    if (!screenStreamRef.current || !video) return null

    if (video.readyState < 2) {
      await new Promise((resolve) => window.setTimeout(resolve, 250))
    }

    const width = video.videoWidth || 1280
    const height = video.videoHeight || 720
    if (!width || !height) return null

    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const context = canvas.getContext('2d')
    if (!context) return null
    context.drawImage(video, 0, 0, width, height)
    return canvas.toDataURL('image/jpeg', 0.82)
  }

  async function buildScreenContext(question) {
    if (!screenStreamRef.current) {
      return { context: '', note: '' }
    }

    try {
      const imageData = await captureSharedFrame()
      if (!imageData) {
        return {
          context: '',
          note: 'Live screen share is active, but the current frame was not ready yet.',
        }
      }

      const vision = await getAssistantVisionContext(imageData, '', question, assistantPreferenceRef.current)
      const context = [
        vision.extracted_text ? `Visible screen text: ${vision.extracted_text}` : '',
        vision.error_message && vision.error_message !== vision.extracted_text ? `Screen issue guess: ${vision.error_message}` : '',
        vision.severity ? `Screen severity: ${vision.severity}` : '',
        vision.fix ? `Screen fix hint: ${vision.fix}` : '',
      ].filter(Boolean).join('\n')

      return {
        context,
        note: vision.extracted_text
          ? 'I also read the current shared screen frame for this reply.'
          : 'I checked the current shared screen frame, but there was no readable error text yet.',
      }
    } catch (error) {
      return {
        context: '',
        note: `Screen sharing stayed on, but frame analysis was unavailable: ${error.message || 'unknown error'}.`,
      }
    }
  }

  async function executeAssistantAction(issueSignature, action, { autoTriggered = false } = {}) {
    const key = `${issueSignature}:${actionKey(action)}`
    setRunningAction(key)
    try {
      const result = await runAssistantAction(issueSignature, action.id, {
        approved: true,
        asAdmin: action.requires_admin,
        params: action.params || {},
      })
      setMessages((prev) => [...prev, createMessage({
        role: 'assistant',
        text: result.output,
        provider: 'local-action',
        actions: result.executed && result.action ? [result.action] : [],
        manualSteps: [],
        issueSignature,
        feedbackEnabled: result.executed,
      })])
      if (autoTriggered) {
        showNotification(result.admin_requested ? 'Windows requested elevation for that command.' : 'Low-risk local command ran automatically.')
      } else {
        showNotification(result.admin_requested ? 'Windows requested elevation for that action.' : 'Action sent to your PC.')
      }

      if (voiceRepliesEnabledRef.current) {
        void speakReply(result.output)
      } else if (liveModeRef.current) {
        scheduleLiveListening(650)
      }
    } catch (error) {
      setMessages((prev) => [...prev, createMessage({
        role: 'assistant',
        text: error.message || 'That action could not be executed.',
        provider: 'local-action',
        actions: [],
        manualSteps: [],
        issueSignature,
      })])
      showNotification(error.message || 'Action failed to execute.', 'error')
    } finally {
      setRunningAction('')
    }
  }

  async function sendQuestion(rawQuestion, { fromVoice = false } = {}) {
    const question = String(rawQuestion || '').trim()
    if (!question || loadingRef.current) return
    clearVoiceSendTimer()
    stopSpeaking()
    if (fromVoice && voiceReplyCapable && !voiceRepliesEnabledRef.current) {
      voiceRepliesEnabledRef.current = true
      setVoiceRepliesEnabled(true)
    }

    const requestedVoiceProfile = resolveVoiceProfileFromPrompt(question)
    if (requestedVoiceProfile) {
      const nextProfile = normalizeVoiceProfile(requestedVoiceProfile)
      const nextVoiceProfile = getVoiceProfile(nextProfile)
      updateAppSettings({ voiceProfile: nextProfile })
      setInput('')
      setVoiceRepliesEnabled(true)
      voiceRepliesEnabledRef.current = true

      setMessages((prev) => [
        ...prev,
        createMessage({ role: 'user', text: question, provider: '' }),
        createMessage({
          role: 'assistant',
          text: nextVoiceProfile.confirmation,
          provider: 'local-voice',
          actions: [],
          manualSteps: [
            'You can change this again in Settings -> Voice reply sound.',
          ],
          issueSignature: 'assistant_overview',
          issueText: question,
        }),
      ])

      if (voiceRepliesEnabledRef.current || fromVoice) {
        void speakReply(nextVoiceProfile.confirmation)
      } else if (liveModeRef.current) {
        scheduleLiveListening(500)
      }
      return
    }

    const currentMessages = messagesRef.current
    const conversationMemory = buildConversationContext(currentMessages, currentAnalysis, question)
    const screenContext = await buildScreenContext(question)
    const context = [conversationMemory.context, screenContext.context].filter(Boolean).join('\n\n')

    if (isScreenVisibilityQuestion(question)) {
      const visibleText = contextLine(screenContext.context, 'Visible screen text:')
      const issueGuess = contextLine(screenContext.context, 'Screen issue guess:')
      const fixHint = contextLine(screenContext.context, 'Screen fix hint:')
      const note = String(screenContext.note || '').trim()
      let responseText = 'No screen is being shared with me right now.'
      const manualSteps = []

      if (screenStreamRef.current) {
        if (visibleText) {
          responseText = `Yes, I can read the shared screen. The clearest visible text right now is: "${compactText(visibleText, 140)}".`
          if (issueGuess) {
            manualSteps.push(`Closest issue on screen: ${compactText(issueGuess, 160)}`)
          }
          if (fixHint) {
            manualSteps.push(`Likely next step: ${compactText(fixHint, 160)}`)
          }
        } else if (issueGuess) {
          responseText = `Yes, I can see the shared screen. I do not have clean OCR text yet, but it looks closest to: ${compactText(issueGuess, 160)}.`
          if (fixHint) {
            manualSteps.push(`Likely next step: ${compactText(fixHint, 160)}`)
          }
        } else if (note) {
          responseText = note.includes('not ready')
            ? 'Screen share is on, but the current frame was not ready yet. Keep the target window visible for a second and ask again.'
            : note
        } else {
          responseText = 'Screen share is on, but I do not have a readable frame from it yet.'
        }
      }

      setInput('')
      setMessages((prev) => [
        ...prev,
        createMessage({ role: 'user', text: question, provider: '' }),
        createMessage({
          role: 'assistant',
          text: responseText,
          provider: 'local-vision',
          actions: [],
          manualSteps,
          issueSignature: 'assistant_overview',
          issueText: question,
        }),
      ])

      if (voiceRepliesEnabledRef.current || fromVoice) {
        void speakReply(responseText)
      } else if (liveModeRef.current) {
        scheduleLiveListening(500)
      }
      return
    }

    setInput('')
    setMessages((prev) => [...prev, createMessage({ role: 'user', text: question, provider: '' })])
    setLoading(true)

    try {
      const data = await chatWithAssistant(question, context, {
        provider: assistantPreferenceRef.current,
        preferGemini: Boolean(liveModeRef.current || screenStreamRef.current || fromVoice),
      })
      const autoRun = shouldAutoRunResponse(data)
      const autoAction = autoRun ? data.actions[0] : null
      const responseActionKeys = autoRun
        ? [autoAction].filter(Boolean).map(actionKey)
        : (data.actions || []).map(actionKey)

      const manualSteps = [...(data.manual_steps || [])]
      if (screenContext.note) {
        manualSteps.push(screenContext.note)
      }

      const responseText = autoRun
        ? `${data.response} Running it now locally because this is a low-risk desktop command.`
        : data.response

      setMessages((prev) => [...prev, createMessage({
        role: 'assistant',
        text: responseText,
        provider: data.provider,
        actions: autoRun ? [] : (data.actions || []),
        manualSteps,
        issueSignature: data.issue_signature,
        systemSummary: data.system_summary || null,
        issueText: question,
        responseActionKeys,
      })])

      if (!autoAction && (voiceRepliesEnabledRef.current || fromVoice)) {
        void speakReply(responseText)
      } else if (liveModeRef.current) {
        scheduleLiveListening(500)
      }

      if (autoAction) {
        await executeAssistantAction(data.issue_signature, autoAction, { autoTriggered: true })
      }
    } catch (error) {
      const fallbackText = error.message || 'I could not reach the assistant backend just now, so no actions were generated.'
      setMessages((prev) => [...prev, createMessage({
        role: 'assistant',
        text: fallbackText,
        provider: 'local',
        actions: [],
        manualSteps: screenContext.note ? [screenContext.note] : [],
        issueSignature: 'general_support',
        issueText: question,
      })])
      if (voiceRepliesEnabledRef.current || fromVoice) {
        void speakReply(fallbackText)
      } else if (liveModeRef.current) {
        scheduleLiveListening(650)
      }
    } finally {
      setLoading(false)
    }
  }

  async function handleSend() {
    clearVoiceSendTimer()
    await sendQuestion(input.trim(), { fromVoice: false })
  }

  async function handleRun(issueSignature, action) {
    await executeAssistantAction(issueSignature, action)
  }

  async function handleFeedback(issueSignature, action, worked) {
    try {
      await submitAssistantFeedback(issueSignature, action.id, worked, action.params || {})
      const targetKey = actionKey(action)
      setMessages((prev) => prev.map((message) => {
        if (message.issueSignature !== issueSignature || !Array.isArray(message.actions) || message.actions.length === 0) {
          return message
        }

        let changed = false
        const nextActions = message.actions.map((candidate) => {
          if (actionKey(candidate) !== targetKey) return candidate
          changed = true
          return applyFeedbackToAction(candidate, worked)
        })

        return changed ? { ...message, actions: nextActions } : message
      }))
      showNotification(worked ? 'Marked as worked. Future ranking updated.' : 'Marked as failed. Future ranking updated.')
    } catch (error) {
      showNotification(error.message || 'Could not store feedback.', 'error')
    }
  }

  async function handleResponseDislike(messageId) {
    const message = messages.find((item) => item.id === messageId)
    if (!message || !message.issueText || message.responseFeedbackGiven) return

    try {
      const result = await submitAssistantResponseFeedback(
        message.issueSignature,
        message.issueText,
        message.text,
        false,
        message.responseActionKeys || [],
      )
      setMessages((prev) => prev.map((item) => (
        item.id === messageId
          ? { ...item, responseFeedbackGiven: true }
          : item
      )))
      const improvementTitle = result?.improvement?.title
      showNotification(
        improvementTitle
          ? `Saved feedback and added self-improvement: ${improvementTitle}`
          : 'I will avoid repeating that same response for similar issues.',
      )
    } catch (error) {
      showNotification(error.message || 'Could not store response feedback.', 'error')
    }
  }

  function handleEditMessage(messageId) {
    const index = messages.findIndex((message) => message.id === messageId)
    if (index < 0) return

    const target = messages[index]
    if (target.role !== 'user') return

    setInput(target.text)
    setMessages((prev) => {
      const truncated = prev.slice(0, index)
      return truncated.length > 0 ? truncated : defaultMessages()
    })
    showNotification('Loaded that message back into the input. Later replies were removed so you can resend it.')
  }

  function handleDeleteMessage(messageId) {
    const index = messages.findIndex((message) => message.id === messageId)
    if (index < 0) return

    const target = messages[index]
    const deleteIds = new Set([messageId])
    const nextMessage = messages[index + 1]

    if (target.role === 'user' && nextMessage?.role === 'assistant' && nextMessage.issueText === target.text) {
      deleteIds.add(nextMessage.id)
    }

    setMessages((prev) => {
      const filtered = prev.filter((message) => !deleteIds.has(message.id))
      return filtered.length > 0 ? filtered : defaultMessages()
    })
    showNotification('Removed that chat message.')
  }

  async function handleCopyMessage(messageId) {
    const message = messages.find((item) => item.id === messageId)
    if (!message) return

    const text = getClipboardText(message)
    if (!text) return

    try {
      await navigator.clipboard.writeText(text)
      showNotification(message.role === 'assistant' && message.issueText ? 'Copied the user prompt and assistant reply.' : 'Copied that message.')
    } catch {
      showNotification('Clipboard copy is not available here.', 'error')
    }
  }

  async function handleToggleLiveMode() {
    const next = !liveModeRef.current
    setLiveMode(next)

    if (next) {
      setVoiceRepliesEnabled(true)
      voiceRepliesEnabledRef.current = true
      if (effectiveVoiceMode === 'backend') {
        setLiveStatus('Go Live is on. I will listen, transcribe after your pause, and keep the turn moving automatically.')
        await startListening({ autoSend: true, keepLive: true })
      } else if (effectiveVoiceMode === 'browser') {
        setLiveStatus('Go Live is on. I will listen, show the transcript in the input, and send the turn after a short pause.')
        await startListening({ autoSend: true, keepLive: true })
      } else {
        setLiveStatus('Go Live is on for screen context and voice replies. Voice input itself is unavailable in this environment.')
        showNotification('Voice capture is not available here yet. You can still type and share the screen.', 'error')
      }
      return
    }

    setLiveStatus('Go Live is off.')
    clearVoiceSendTimer()
    stopListening({ keepLive: false })
    stopSpeaking()
  }

  const inputPlaceholder = listening
    ? effectiveVoiceMode === 'backend'
      ? 'Listening for your voice... I will send it after a short pause'
      : 'Listening for your voice...'
    : voiceBusy
      ? 'Transcribing your voice into text...'
    : liveMode
      ? effectiveVoiceMode === 'backend'
        ? 'Press the mic to talk, or type. Shared screen frames are used when you send...'
        : 'Speak or type. Shared screen frames are used when you send...'
      : 'Describe the issue or task on this PC...'
  const liveVisualActive = listening || speaking || voiceBusy
  const voiceButtonDisabled = loading || voiceBusy || effectiveVoiceMode === 'none'
  const voiceReplyCapable = ttsSupported || openAiVoiceAvailable
  const providerLabel = activeAssistantProvider === 'openai'
    ? 'OpenAI'
    : activeAssistantProvider === 'gemini'
      ? 'Gemini'
      : activeAssistantProvider === 'auto'
        ? 'Auto'
        : 'Local'
  const voiceModeLabel = effectiveVoiceMode === 'browser'
    ? 'live transcript'
    : effectiveVoiceMode === 'backend'
      ? 'openai transcription'
      : 'voice unavailable'
  const providerCards = [
    {
      key: 'openai',
      label: 'OpenAI',
      summary: 'chat + voice',
      accent: 'rgba(59, 130, 246, 0.92)',
      border: 'rgba(59, 130, 246, 0.22)',
      background: 'rgba(59, 130, 246, 0.08)',
      status: availableProviders.openai,
    },
    {
      key: 'gemini',
      label: 'Gemini',
      summary: 'chat + vision',
      accent: 'rgba(0, 245, 212, 0.92)',
      border: 'rgba(0, 245, 212, 0.22)',
      background: 'rgba(0, 245, 212, 0.08)',
      status: availableProviders.gemini,
    },
    {
      key: 'local',
      label: 'Local',
      summary: 'safe commands',
      accent: 'rgba(255, 209, 102, 0.92)',
      border: 'rgba(255, 209, 102, 0.22)',
      background: 'rgba(255, 209, 102, 0.08)',
      status: availableProviders.local || { available: true, message: 'Local assistant ready.' },
    },
  ]
  const transcriptPreview = interimTranscript
    ? compactText(interimTranscript, 140)
    : listening || voiceBusy
      ? compactText(input, 140)
      : ''
  const collapsedLiveSummary = [
    activeAssistantProvider === 'local' ? 'local ready' : `${providerLabel.toLowerCase()} selected`,
    liveMode ? 'live on' : 'live off',
    effectiveVoiceMode === 'none' ? 'voice unavailable' : voiceModeLabel,
    screenSharing ? 'screen shared' : 'no screen',
  ].join(' | ')
  const composerHint = transcriptPreview
    ? `Heard: ${transcriptPreview}`
    : listening
      ? effectiveVoiceMode === 'browser'
        ? 'Listening live and filling the box as you speak.'
        : 'Listening live and transcribing automatically after your pause.'
      : voiceBusy
        ? 'Turning the recording into text now.'
        : input.trim() && liveMode
          ? 'Voice draft is in the box. Edit it or press send.'
          : ''
  const shellClasses = embedded
    ? 'flex min-h-0 flex-1 flex-col overflow-hidden rounded-[30px] border border-[#1A2432] bg-[linear-gradient(180deg,rgba(14,18,26,0.98),rgba(9,12,18,0.98))] shadow-[0_24px_80px_rgba(0,0,0,0.32)] animate-slide-up'
    : 'flex h-full w-[440px] min-w-[440px] flex-col border-l border-[#1E2433] bg-[#0F1117] animate-slide-up'
  const shellHeaderWidth = embedded ? 'mx-auto w-full max-w-[980px]' : ''
  const messagesWidth = embedded ? 'mx-auto w-full max-w-[980px] space-y-5' : 'space-y-4'
  const composerWidth = embedded ? 'mx-auto w-full max-w-[980px]' : ''
  const assistantHeadline = embedded ? 'Ctrl + You Chat' : 'Ctrl + You Assistant'
  const assistantSubtext = selectedProviderStatus?.available
    ? activeAssistantProvider === 'local'
      ? 'Local mode is ready for safe commands and fix flows.'
      : `${selectedProviderStatus.model} ready via ${providerLabel}`
    : (selectedProviderStatus?.message || assistantStatus.message)
  const modelOptions = [
    { value: 'auto', label: 'Auto' },
    { value: 'openai', label: availableProviders.openai?.model || 'OpenAI' },
    { value: 'gemini', label: availableProviders.gemini?.model || 'Gemini' },
    { value: 'local', label: 'Local' },
  ]

  return (
    <aside className={shellClasses}>
      <div className={`border-b border-[#1E2433] ${embedded ? 'bg-[#0A0F16]/70 backdrop-blur-sm' : ''}`}>
        <div className={`${shellHeaderWidth} flex items-center justify-between gap-3 px-4 py-3`}>
          <div className="flex min-w-0 items-center gap-3">
          <div className={`assistant-live-orb ${liveVisualActive ? 'live-active' : ''}`} />
          <div className="min-w-0">
            <div className="text-sm font-display font-semibold text-[#E8ECF4]">{assistantHeadline}</div>
            <div className="text-[10px] font-mono text-[#4A5568] truncate">
              {assistantSubtext}
            </div>
          </div>
        </div>
        {onClose && (
          <button onClick={onClose} className="text-[#4A5568] hover:text-[#E8ECF4] transition-colors">
            <X size={15} />
          </button>
        )}
        </div>
      </div>

      {!embedded && (
      <div className={`border-b border-[#1E2433] bg-[#0C1017] ${embedded ? 'bg-[#0B1017]/72' : ''}`}>
        <div className={`${shellHeaderWidth} px-4 py-3`}>
          <div className="rounded-[24px] border border-[#1E2433] bg-[radial-gradient(circle_at_top,rgba(18,33,46,0.9),rgba(11,15,22,0.98)_55%)] p-4 space-y-4 shadow-[0_20px_60px_rgba(0,0,0,0.28)]">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 space-y-1">
              <div className="text-[10px] font-mono tracking-[0.24em] text-[#00F5D4]">// LIVE ASSIST</div>
              <div className="text-sm text-[#E8ECF4] leading-relaxed">
                Talk naturally, keep the transcript in the box, and pull screen context into the same reply.
              </div>
              <div className="text-[11px] text-[#8892A4] leading-relaxed">
                {selectedProviderStatus?.message || assistantStatus.message}
              </div>
            </div>
            <div className="flex flex-col items-end gap-2 flex-shrink-0">
              <label className="relative rounded-xl border border-[#1E2433] bg-[#121722] px-2.5 py-2 text-[10px] font-mono text-[#8892A4]">
                <select
                  value={assistantPreference}
                  onChange={(event) => setAssistantPreference(event.target.value)}
                  className="appearance-none bg-transparent pr-4 outline-none text-[#E8ECF4]"
                  title={selectedProviderStatus?.message || 'Choose the assistant provider'}
                >
                  <option value="auto" className="bg-[#121722] text-[#E8ECF4]">Auto</option>
                  <option value="openai" className="bg-[#121722] text-[#E8ECF4]">OpenAI</option>
                  <option value="gemini" className="bg-[#121722] text-[#E8ECF4]">Gemini</option>
                  <option value="local" className="bg-[#121722] text-[#E8ECF4]">Local</option>
                </select>
              </label>
              <button
                onClick={() => setLivePanelExpanded((value) => !value)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#1E2433] bg-[#0F141D] px-2.5 py-1.5 text-[10px] font-mono text-[#8892A4] hover:border-[#2A3244] hover:text-[#E8ECF4] transition-colors"
                title={livePanelExpanded ? 'Collapse live assist details' : 'Expand live assist details'}
              >
                <ChevronRight size={12} className={`transition-transform ${livePanelExpanded ? 'rotate-90' : ''}`} />
                {livePanelExpanded ? 'Collapse' : 'Expand'}
              </button>
            </div>
          </div>

          <div className="flex items-center gap-2 text-[10px] font-mono flex-wrap">
            <span className={`px-2 py-1 rounded-full border ${liveMode ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#06D6A0]' : 'border-[#1E2433] text-[#4A5568]'}`}>
              {liveMode ? 'live on' : 'live off'}
            </span>
            <span className={`px-2 py-1 rounded-full border ${activeAssistantProvider === 'openai' ? 'border-[#3B82F6]/30 bg-[#3B82F6]/10 text-[#93C5FD]' : activeAssistantProvider === 'gemini' ? 'border-[#00F5D4]/30 bg-[#00F5D4]/10 text-[#B7FFF5]' : 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFD166]'}`}>
              {providerLabel}
            </span>
            <span className={`px-2 py-1 rounded-full border ${effectiveVoiceMode === 'none' ? 'border-[#FF4D4D]/20 text-[#FF8080]' : 'border-[#1E2433] text-[#8892A4]'}`}>
              {voiceModeLabel}
            </span>
            <span className={`px-2 py-1 rounded-full border ${screenSharing ? 'border-[#A855F7]/30 bg-[#A855F7]/10 text-[#D8B4FE]' : 'border-[#1E2433] text-[#4A5568]'}`}>
              {screenSharing ? 'screen shared' : 'no screen'}
            </span>
          </div>

          {!livePanelExpanded ? (
            <div className="rounded-[20px] border border-[#1E2433] bg-[#10141D] px-4 py-3 text-[11px] text-[#8892A4] leading-relaxed">
              {collapsedLiveSummary}
            </div>
          ) : (
            <>
              <div className="grid grid-cols-3 gap-2">
                {providerCards.map((card) => {
                  const active = activeAssistantProvider === card.key
                  const available = card.key === 'local' ? true : Boolean(card.status?.available)
                  return (
                    <button
                      key={card.key}
                      onClick={() => setAssistantPreference(card.key)}
                      className={`rounded-2xl border px-3 py-2 text-left transition-colors ${active ? 'shadow-[0_0_0_1px_rgba(255,255,255,0.04)]' : ''}`}
                      style={{
                        borderColor: active ? card.accent : card.border,
                        background: active ? card.background : 'rgba(14, 19, 27, 0.86)',
                      }}
                      title={card.status?.message || `${card.label} ${available ? 'is ready.' : 'is not available right now.'}`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-semibold text-[#E8ECF4]">{card.label}</span>
                        <span
                          className="inline-block h-2.5 w-2.5 rounded-full"
                          style={{ backgroundColor: available ? card.accent : '#FF6B6B', boxShadow: available ? `0 0 10px ${card.accent}` : '0 0 8px rgba(255, 107, 107, 0.4)' }}
                        />
                      </div>
                      <div className="mt-1 text-[10px] font-mono text-[#4A5568]">{card.summary}</div>
                      <div className={`mt-2 text-[10px] font-mono ${available ? 'text-[#B7FFF5]' : 'text-[#FFB6B6]'}`}>
                        {active ? 'selected' : available ? 'ready' : 'offline'}
                      </div>
                    </button>
                  )
                })}
              </div>

              {(liveMode || speaking || listening || screenSharing || liveStatus || interimTranscript || voiceBusy) && (
                <div className="rounded-[22px] border border-[#1E2433] bg-[#10141D] p-4 space-y-3">
                  <div className="flex items-center gap-3">
                    <div className={`assistant-live-orb ${liveVisualActive ? 'live-active' : ''}`} />
                    <div className="flex-1 min-w-0 space-y-2">
                      <div className="voice-bars">
                        {voiceBars.map((value, index) => (
                          <span
                            key={`voice-bar-${index}`}
                            className="voice-bar"
                            style={{ '--voice-scale': `${value}` }}
                          />
                        ))}
                      </div>
                      <div className="text-[11px] text-[#8892A4] leading-relaxed">
                        {liveStatus || 'Ready for a typed command, voice turn, or shared-screen question.'}
                      </div>
                      {transcriptPreview && (
                        <div className="rounded-xl border border-[#00F5D4]/20 bg-[#00F5D4]/5 px-3 py-2 text-[11px] text-[#B7FFF5]">
                          {composerHint}
                        </div>
                      )}
                    </div>
                  </div>

                  {screenSharing && (
                    <div className="space-y-2">
                      <video ref={screenPreviewRef} className="w-full h-28 rounded-2xl border border-[#1E2433] bg-[#0B0E14] object-cover" autoPlay muted playsInline />
                      <div className="text-[10px] font-mono text-[#4A5568]">
                        Windows lets you pick an entire screen or just one window. I sample the current frame only when you send or speak.
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </div>
      </div>
      )}

      <div className="flex-1 overflow-y-auto px-4 py-5">
        <div className={messagesWidth}>
        {messages.map((message) => (
          <div key={message.id} className={`flex gap-2 ${message.role === 'user' ? 'justify-end' : ''}`}>
            {message.role !== 'user' && (
              <div className="w-6 h-6 rounded bg-[#00F5D4]/10 border border-[#00F5D4]/20 flex-shrink-0 flex items-center justify-center mt-0.5">
                <Bot size={12} className="text-[#00F5D4]" />
              </div>
            )}

            <div className={`max-w-[90%] rounded-lg px-3 py-2 text-xs leading-relaxed font-body ${message.role === 'assistant'
              ? 'bg-[#161A24] border border-[#1E2433] text-[#E8ECF4]'
              : 'bg-[#3B82F6]/10 border border-[#3B82F6]/20 text-[#E8ECF4] text-right'
            }`}
            >
              <div>{message.text}</div>

              {message.provider && message.role === 'assistant' && (
                <div className="mt-2 text-[10px] font-mono text-[#4A5568] uppercase tracking-widest">
                  {message.provider}
                </div>
              )}

              {message.manualSteps?.length > 0 && (
                <div className="mt-3 space-y-1.5">
                  {message.manualSteps.map((step, stepIndex) => (
                    <div key={`${message.id}-step-${stepIndex}`} className="text-[11px] text-[#8892A4] flex gap-2">
                      <span className="text-[#00F5D4]">-</span>
                      <span>{step}</span>
                    </div>
                  ))}
                </div>
              )}

              {message.actions?.length > 0 && (
                <div className="mt-3 space-y-2">
                  {message.actions.map((action) => (
                    <ActionCard
                      key={`${message.issueSignature}:${actionKey(action)}`}
                      action={action}
                      issueSignature={message.issueSignature}
                      onRun={handleRun}
                      showRun={!message.feedbackEnabled}
                      showFeedback={Boolean(message.feedbackEnabled)}
                      running={runningAction === `${message.issueSignature}:${actionKey(action)}`}
                      onFeedback={message.feedbackEnabled ? handleFeedback : null}
                    />
                  ))}
                </div>
              )}

              <div className={`mt-3 flex items-center gap-2 flex-wrap ${message.role === 'user' ? 'justify-end' : ''}`}>
                <button
                  onClick={() => handleCopyMessage(message.id)}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded border border-[#1E2433] text-[#8892A4] bg-[#0C1017] text-[10px] font-mono hover:text-[#E8ECF4] hover:border-[#2A3244] transition-colors"
                >
                  <Copy size={11} /> Copy
                </button>

                {message.role === 'user' && (
                  <>
                    <button
                      onClick={() => handleEditMessage(message.id)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded border border-[#3B82F6]/30 text-[#93C5FD] bg-[#3B82F6]/10 text-[10px] font-mono hover:bg-[#3B82F6]/20 transition-colors"
                    >
                      <Pencil size={11} /> Edit
                    </button>
                    <button
                      onClick={() => handleDeleteMessage(message.id)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded border border-[#FF4D4D]/30 text-[#FF8080] bg-[#FF4D4D]/10 text-[10px] font-mono hover:bg-[#FF4D4D]/20 transition-colors"
                    >
                      <Trash2 size={11} /> Remove
                    </button>
                  </>
                )}

                {message.role === 'assistant' && (
                  <>
                    {message.issueText && (
                      <button
                        onClick={() => handleResponseDislike(message.id)}
                        disabled={message.responseFeedbackGiven}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded border border-[#FFD166]/30 text-[#FFD166] bg-[#FFD166]/10 text-[10px] font-mono hover:bg-[#FFD166]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                      >
                        <ThumbsDown size={11} />
                        {message.responseFeedbackGiven ? 'Feedback saved' : "Didn't like this response"}
                      </button>
                    )}
                    <button
                      onClick={() => handleDeleteMessage(message.id)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded border border-[#FF4D4D]/30 text-[#FF8080] bg-[#FF4D4D]/10 text-[10px] font-mono hover:bg-[#FF4D4D]/20 transition-colors"
                    >
                      <Trash2 size={11} /> Remove
                    </button>
                  </>
                )}
              </div>
            </div>

            {message.role === 'user' && (
              <div className="w-6 h-6 rounded bg-[#3B82F6]/10 border border-[#3B82F6]/20 flex-shrink-0 flex items-center justify-center mt-0.5">
                <User size={12} className="text-[#3B82F6]" />
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div className="flex gap-2">
            <div className="w-6 h-6 rounded bg-[#00F5D4]/10 border border-[#00F5D4]/20 flex-shrink-0 flex items-center justify-center mt-0.5">
              <Bot size={12} className="text-[#00F5D4]" />
            </div>
            <div className="bg-[#161A24] border border-[#1E2433] rounded-lg px-3 py-2">
              <Loader2 size={14} className="text-[#00F5D4] animate-spin" />
            </div>
          </div>
        )}
        <div ref={bottomRef} />
        </div>
      </div>

      <div className={`border-t border-[#1E2433] space-y-2 bg-[#0A0F16]/78 p-3 ${embedded ? 'backdrop-blur-sm' : ''}`}>
        <div className={composerWidth}>
        <div className="text-[10px] text-[#4A5568] font-mono">Examples: dll missing, no internet, java path issue, slow startup, camera not working, play Chanel on Apple Music</div>
        {composerHint && (
          <div className="voice-composer-status">
            {composerHint}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleToggleLiveMode}
            className={`inline-flex items-center justify-center gap-2 px-3 py-2 rounded-xl border text-[11px] font-mono transition-colors ${
              liveMode
                ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#06D6A0]'
                : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#00F5D4]/30 hover:text-[#E8ECF4]'
            }`}
          >
            <Sparkles size={12} />
            {liveMode ? 'Go Live On' : 'Go Live'}
          </button>

          <button
            onClick={() => {
              const next = !voiceRepliesEnabled
              setVoiceRepliesEnabled(next)
              voiceRepliesEnabledRef.current = next
              if (!next) {
                stopSpeaking()
              }
            }}
            disabled={!voiceReplyCapable}
            className={`inline-flex items-center justify-center gap-2 px-3 py-2 rounded-xl border text-[11px] font-mono transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
              voiceRepliesEnabled
                ? 'border-[#3B82F6]/30 bg-[#3B82F6]/10 text-[#93C5FD]'
                : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#3B82F6]/30 hover:text-[#E8ECF4]'
            }`}
          >
            {voiceRepliesEnabled ? <Volume2 size={12} /> : <VolumeX size={12} />}
            Voice Replies
          </button>

          <button
            onClick={() => {
              if (screenSharing) {
                stopScreenShare()
              } else {
                void startScreenShare()
              }
            }}
            className={`inline-flex items-center justify-center gap-2 px-3 py-2 rounded-xl border text-[11px] font-mono transition-colors ${
              screenSharing
                ? 'border-[#A855F7]/30 bg-[#A855F7]/10 text-[#D8B4FE]'
                : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#A855F7]/30 hover:text-[#E8ECF4]'
            }`}
          >
            <Monitor size={12} />
            {screenSharing ? 'Stop Share' : 'Share Screen'}
          </button>
        </div>
        <div className={`voice-composer-shell ${liveVisualActive ? 'voice-active' : ''} ${listening ? 'voice-listening' : ''} ${speaking ? 'voice-speaking' : ''}`}>
          <label className="assistant-model-select">
            <span className="assistant-model-label">Model</span>
            <select
              value={assistantPreference}
              onChange={(event) => setAssistantPreference(event.target.value)}
              className="assistant-model-input"
              title={selectedProviderStatus?.message || 'Choose the assistant provider'}
            >
              {modelOptions.map((option) => (
                <option key={option.value} value={option.value} className="bg-[#121722] text-[#E8ECF4]">
                  {option.label}
                </option>
              ))}
            </select>
          </label>

          <input
            type="text"
            value={input}
            onChange={(event) => {
              if (voiceSendTimerRef.current) {
                clearVoiceSendTimer()
                setLiveStatus('Voice draft captured in the input. Edit it or press send when ready.')
              }
              setInput(event.target.value)
            }}
            onKeyDown={(event) => event.key === 'Enter' && handleSend()}
            placeholder={inputPlaceholder}
            className="flex-1 min-w-0 bg-transparent px-1 py-2.5 text-sm font-body text-[#E8ECF4] placeholder-[#4A5568] outline-none"
          />

          <button
            onClick={() => {
              if (listening) {
                stopListening({ keepLive: liveModeRef.current })
              } else {
                void startListening({ autoSend: true, keepLive: liveModeRef.current })
              }
            }}
            disabled={voiceButtonDisabled}
            className={`w-10 h-10 rounded-xl border flex items-center justify-center transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
              listening
                ? 'bg-[#FF4D4D]/10 border-[#FF4D4D]/30 text-[#FF8080]'
                : 'bg-[#121722] border-[#1E2433] text-[#8892A4] hover:border-[#00F5D4]/30 hover:text-[#00F5D4]'
            }`}
            title={effectiveVoiceMode === 'backend' ? 'Start voice input with automatic pause detection' : 'Start voice input'}
          >
            {voiceBusy ? <Loader2 size={13} className="animate-spin" /> : listening ? <MicOff size={13} /> : <Mic size={13} />}
          </button>

          <button
            onClick={handleSend}
            disabled={!input.trim() || loading}
            className="w-10 h-10 rounded-xl bg-[#00F5D4]/10 border border-[#00F5D4]/30 flex items-center justify-center text-[#00F5D4] hover:bg-[#00F5D4]/20 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            {loading ? <Loader2 size={13} className="animate-spin" /> : <Send size={13} />}
          </button>
        </div>
        </div>
      </div>
    </aside>
  )
}
