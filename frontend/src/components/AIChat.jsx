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
  RotateCcw,
  Trash2,
  Mic,
  MicOff,
  Volume2,
  VolumeX,
  Monitor,
  Copy,
  ChevronRight,
  ChevronDown,
  Globe2,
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
  normalizeVoiceEngine,
  normalizeVoiceProfile,
  resolveVoiceProfileFromPrompt,
} from '../utils/voiceProfiles'
import MessageFormattedText from './MessageFormattedText'

const CHAT_STORAGE_KEY = 'ctrl-you.assistant-chat.v2'
const LIVE_PREFS_STORAGE_KEY = 'ctrl-you.assistant-live.v2'
const PROFILE_AVATAR_STORAGE_KEY = 'ctrl-you.profile-avatar.v1'
const COMPOSER_EXAMPLES = [
  'dll missing in GTA Myriad',
  'open display settings',
  'set a timer for 10 seconds',
  'scan C drive junk safely',
  'play GOT theme on YouTube',
  'camera not working after update',
]
const CONTEXT_STOPWORDS = new Set([
  'a', 'an', 'and', 'are', 'be', 'can', 'could', 'did', 'do', 'for', 'from', 'have', 'help', 'how',
  'i', 'if', 'in', 'into', 'is', 'it', 'me', 'my', 'of', 'on', 'or', 'please', 'that', 'the', 'this',
  'to', 'what', 'when', 'with', 'you', 'your',
])

function getSpeechRecognitionCtor() {
  if (typeof window === 'undefined') return null
  return window.SpeechRecognition || window.webkitSpeechRecognition || null
}

function readStoredAvatar() {
  if (typeof window === 'undefined') return ''
  try {
    return window.localStorage.getItem(PROFILE_AVATAR_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

function ChatGptMark({ size = 14 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true" className="drop-shadow-[0_0_8px_rgba(88,255,216,0.72)]">
      <path
        fill="currentColor"
        d="M22.282 9.821a5.985 5.985 0 0 0-.516-4.911 6.046 6.046 0 0 0-6.51-2.9A6.065 6.065 0 0 0 4.981 4.182a5.985 5.985 0 0 0-3.998 2.9 6.046 6.046 0 0 0 .743 7.097 5.98 5.98 0 0 0 .511 4.91 6.051 6.051 0 0 0 6.515 2.9A5.985 5.985 0 0 0 13.26 24a6.056 6.056 0 0 0 5.772-4.206 5.99 5.99 0 0 0 3.997-2.9 6.056 6.056 0 0 0-.747-7.073ZM13.26 22.43a4.476 4.476 0 0 1-2.877-1.041l.142-.08 4.778-2.759a.795.795 0 0 0 .393-.681v-6.737l2.02 1.169a.071.071 0 0 1 .039.052v5.583a4.504 4.504 0 0 1-4.495 4.494Zm-9.661-4.126a4.471 4.471 0 0 1-.535-3.014l.142.085 4.783 2.758a.771.771 0 0 0 .781 0l5.843-3.369v2.333a.08.08 0 0 1-.034.061L9.74 19.95a4.499 4.499 0 0 1-6.141-1.646ZM2.341 7.896a4.485 4.485 0 0 1 2.365-1.973V11.6a.766.766 0 0 0 .388.676l5.814 3.354-2.02 1.169a.076.076 0 0 1-.071 0l-4.83-2.787a4.504 4.504 0 0 1-1.646-6.116Zm16.596 3.855-5.833-3.387L15.12 7.2a.076.076 0 0 1 .071 0l4.83 2.791a4.494 4.494 0 0 1-.676 8.104v-5.677a.79.79 0 0 0-.407-.667Zm2.011-3.023-.142-.085-4.774-2.782a.776.776 0 0 0-.785 0L9.409 9.23V6.897a.066.066 0 0 1 .028-.061l4.83-2.787a4.499 4.499 0 0 1 6.68 4.66ZM8.307 12.863l-2.02-1.164a.08.08 0 0 1-.039-.061V6.074a4.499 4.499 0 0 1 7.376-3.453l-.142.08-4.779 2.758a.795.795 0 0 0-.392.682Zm1.097-2.365 2.602-1.5 2.607 1.5v2.999l-2.597 1.5-2.607-1.5Z"
      />
    </svg>
  )
}

function GeminiMark({ size = 14 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M12 2.8c.8 4.7 3.5 7.4 8.2 8.2-4.7.8-7.4 3.5-8.2 8.2-.8-4.7-3.5-7.4-8.2-8.2 4.7-.8 7.4-3.5 8.2-8.2Z" fill="currentColor" />
      <path d="M18.7 3.7c.3 1.7 1.3 2.7 3 3-1.7.3-2.7 1.3-3 3-.3-1.7-1.3-2.7-3-3 1.7-.3 2.7-1.3 3-3Z" fill="currentColor" opacity="0.72" />
    </svg>
  )
}

function AssistantAvatar({ provider }) {
  const normalizedProvider = String(provider || 'local').toLowerCase()
  if (normalizedProvider.includes('openai')) {
    return (
      <div className="w-7 h-7 rounded-lg bg-[#06110F] border border-[#10A37F]/35 flex-shrink-0 flex items-center justify-center mt-0.5 text-[#78FFD7] shadow-[0_0_16px_rgba(16,163,127,0.18),inset_0_0_14px_rgba(16,163,127,0.08)]">
        <ChatGptMark size={16} />
      </div>
    )
  }
  if (normalizedProvider.includes('gemini')) {
    return (
      <div className="w-7 h-7 rounded-lg bg-[linear-gradient(135deg,rgba(66,133,244,0.18),rgba(168,85,247,0.16))] border border-[#8B5CF6]/25 flex-shrink-0 flex items-center justify-center mt-0.5 text-[#BBA7FF]">
        <GeminiMark size={15} />
      </div>
    )
  }
  if (normalizedProvider.includes('web') || normalizedProvider.includes('online_db')) {
    return (
      <div className="w-7 h-7 rounded-lg bg-[#3B82F6]/10 border border-[#3B82F6]/25 flex-shrink-0 flex items-center justify-center mt-0.5">
        <Globe2 size={14} className="text-[#93C5FD]" />
      </div>
    )
  }
  return (
    <div className="w-7 h-7 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/20 flex-shrink-0 flex items-center justify-center mt-0.5">
      <Bot size={13} className="text-[#00F5D4]" />
    </div>
  )
}

function UserAvatar({ avatarDataUrl }) {
  return (
    <div className="w-7 h-7 rounded-lg bg-[#3B82F6]/10 border border-[#3B82F6]/20 flex-shrink-0 flex items-center justify-center mt-0.5 overflow-hidden">
      {avatarDataUrl ? (
        <img src={avatarDataUrl} alt="You" className="h-full w-full object-cover" />
      ) : (
        <User size={13} className="text-[#3B82F6]" />
      )}
    </div>
  )
}

function ProviderHeaderOrb({ provider, active = false }) {
  const normalizedProvider = String(provider || 'local').toLowerCase()
  const content = normalizedProvider.includes('openai')
    ? <ChatGptMark size={24} />
    : normalizedProvider.includes('gemini')
      ? <GeminiMark size={23} />
      : normalizedProvider.includes('web') || normalizedProvider.includes('online_db')
        ? <Globe2 size={22} />
        : <Bot size={22} />
  const toneClass = normalizedProvider.includes('openai')
    ? 'provider-openai'
    : normalizedProvider.includes('gemini')
      ? 'provider-gemini'
      : normalizedProvider.includes('web') || normalizedProvider.includes('online_db')
        ? 'provider-web'
        : 'provider-local'

  return (
    <div className={`assistant-provider-orb ${toneClass} ${active ? 'live-active' : ''}`}>
      {content}
    </div>
  )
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

function friendlyTranscriptionError(error) {
  const text = String(error?.message || error || '').trim()
  if (!text) return 'Voice transcription failed. Please try again.'
  if (text.length > 220 || text.includes('base64') || text.includes('data:audio') || text.includes('audio_data')) {
    return 'Voice transcription failed before text could be extracted. Please retry, or check the selected speech provider/API key.'
  }
  return text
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
  const value = String(text || '')
    .trim()
    .toLowerCase()
    .replace(/\bscr+e+n\b/g, 'screen')
    .replace(/\bshar(?:ed|e)?\s+scr+e+n\b/g, 'shared screen')
  if (!value) return false

  return (
    /\bcan you see(?: my)? (?:screen|window|display)\b/.test(value)
    || /\bcan you read(?: my)? (?:screen|window|display)\b/.test(value)
    || /\bwhat do you see on(?: my)? (?:screen|window|display)\b/.test(value)
    || /\bdo you see(?: my)? (?:screen|window|display)\b/.test(value)
    || /\bdo you see .*?\b(?:screen|window|display)\b/.test(value)
    || (/\b(?:see|read|look|watch|visible)\b/.test(value) && /\b(?:screen|window|display|shared)\b/.test(value))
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
  const [speakingMessageId, setSpeakingMessageId] = useState('')
  const [screenSharing, setScreenSharing] = useState(false)
  const [speechSupported, setSpeechSupported] = useState(Boolean(getSpeechRecognitionCtor()))
  const [speechRecognitionHealthy, setSpeechRecognitionHealthy] = useState(true)
  const [mediaCaptureSupported, setMediaCaptureSupported] = useState(supportsMediaCapture())
  const [ttsSupported, setTtsSupported] = useState(typeof window !== 'undefined' && 'speechSynthesis' in window)
  const [voiceBusy, setVoiceBusy] = useState(false)
  const [voiceBars, setVoiceBars] = useState(defaultVoiceBars())
  const [interimTranscript, setInterimTranscript] = useState('')
  const [avatarDataUrl, setAvatarDataUrl] = useState(() => readStoredAvatar())
  const [inputFocused, setInputFocused] = useState(false)
  const [exampleIndex, setExampleIndex] = useState(0)
  const [micLevel, setMicLevel] = useState(0)
  const [liveStatus, setLiveStatus] = useState('')
  const bottomRef = useRef(null)
  const messagesRef = useRef(messages)
  const loadingRef = useRef(false)
  const liveModeRef = useRef(liveMode)
  const voiceRepliesEnabledRef = useRef(voiceRepliesEnabled)
  const speakingRef = useRef(speaking)
  const speakingMessageIdRef = useRef(speakingMessageId)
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
    speakingRef.current = speaking
  }, [speaking])

  useEffect(() => {
    speakingMessageIdRef.current = speakingMessageId
  }, [speakingMessageId])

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
    if (typeof window === 'undefined') return undefined

    function toggleVoiceRepliesFromShortcut() {
      setVoiceRepliesEnabled((current) => {
        const next = !current
        voiceRepliesEnabledRef.current = next
        if (!next) {
          stopSpeaking()
          setLiveStatus('Voice replies are off.')
        } else {
          setLiveStatus('Voice replies are on.')
        }
        showNotification(next ? 'Voice replies turned on.' : 'Voice replies turned off.')
        return next
      })
    }

    function readLastResponseFromShortcut() {
      const lastAssistantMessage = [...messagesRef.current]
        .reverse()
        .find((message) => message.role === 'assistant' && !message.isSeed && String(message.text || '').trim())
      if (!lastAssistantMessage) {
        showNotification('No assistant response to read yet.', 'error')
        return
      }
      if (speakingRef.current && speakingMessageIdRef.current === lastAssistantMessage.id) {
        stopSpeaking()
        return
      }
      setSpeakingMessageId(lastAssistantMessage.id)
      void speakReply(lastAssistantMessage.text, { force: true })
    }

    function refreshAvatar(event) {
      if (!event || event.key === PROFILE_AVATAR_STORAGE_KEY) {
        setAvatarDataUrl(readStoredAvatar())
      }
    }

    window.addEventListener('ctrl-you-toggle-voice-replies', toggleVoiceRepliesFromShortcut)
    window.addEventListener('ctrl-you-read-last-response', readLastResponseFromShortcut)
    window.addEventListener('storage', refreshAvatar)
    window.addEventListener('focus', refreshAvatar)
    return () => {
      window.removeEventListener('ctrl-you-toggle-voice-replies', toggleVoiceRepliesFromShortcut)
      window.removeEventListener('ctrl-you-read-last-response', readLastResponseFromShortcut)
      window.removeEventListener('storage', refreshAvatar)
      window.removeEventListener('focus', refreshAvatar)
    }
  }, [])

  useEffect(() => {
    const id = window.setInterval(() => {
      setExampleIndex((current) => (current + 1) % COMPOSER_EXAMPLES.length)
    }, 2800)
    return () => window.clearInterval(id)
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
  const voiceEngineStatusMap = assistantStatus.voice_engines || {}
  const selectedVoiceProfile = normalizeVoiceProfile(appSettings?.voiceProfile)
  const selectedVoiceEngine = normalizeVoiceEngine(appSettings?.voiceEngine)
  const openAiVoiceAvailable = Boolean(availableProviders.openai?.available || assistantStatus.provider === 'openai')
  const browserVoiceMode = speechSupported && speechRecognitionHealthy
  const backendVoiceMode = openAiVoiceAvailable && mediaCaptureSupported
  const effectiveVoiceMode = backendVoiceMode ? 'backend' : browserVoiceMode ? 'browser' : 'none'

  function resetVoiceBars() {
    setVoiceBars(defaultVoiceBars())
    setMicLevel(0)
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
      setMicLevel(micLevelRef.current)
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
    setSpeakingMessageId('')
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

  async function speakReply(text, { force = false } = {}) {
    if (!force && !voiceRepliesEnabledRef.current) {
      if (liveModeRef.current) {
        scheduleLiveListening(450)
      }
      setSpeakingMessageId('')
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
      setSpeakingMessageId('')
      return
    }

    const voiceProfile = getVoiceProfile(selectedVoiceProfile)
    const browserVoices = typeof window !== 'undefined' && 'speechSynthesis' in window
      ? (window.speechSynthesis.getVoices?.() || [])
      : []
    const preferredBrowserVoice = findPreferredSpeechVoice(browserVoices, selectedVoiceProfile)
    const fallbackBrowserVoice = preferredBrowserVoice || findPreferredSpeechVoice(browserVoices, 'soft_english')
    const shouldPreferBrowserVoice = selectedVoiceEngine === 'browser'
      || (Boolean(fallbackBrowserVoice) && selectedVoiceEngine === 'auto' && voiceProfile.preferBrowser)

    if (!shouldPreferBrowserVoice) {
      try {
        setSpeaking(true)
        const speech = await synthesizeAssistantSpeech(message, {
          provider: selectedVoiceEngine === 'openai' ? 'openai' : assistantPreferenceRef.current,
          voiceProfile: selectedVoiceProfile,
          voiceEngine: selectedVoiceEngine,
        })
        if (requestId !== speechRequestRef.current) {
          setSpeaking(false)
          setSpeakingMessageId('')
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
          setSpeakingMessageId('')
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
          setSpeakingMessageId('')
          if (liveModeRef.current) {
            scheduleLiveListening(450)
          }
        }
        await audio.play()
        return
      } catch (error) {
        setLiveStatus('The selected reply voice engine is unavailable right now, so I switched to local speech.')
      }
    }

    if (!ttsSupported || typeof window === 'undefined') {
      setSpeaking(false)
      setSpeakingMessageId('')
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
      setSpeakingMessageId('')
      if (liveModeRef.current) {
        scheduleLiveListening(450)
      }
    }
    utterance.onerror = () => {
      if (requestId !== speechRequestRef.current) return
      setSpeaking(false)
      setSpeakingMessageId('')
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
          showNotification(friendlyTranscriptionError(error), 'error')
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
    const stream = screenStreamRef.current
    if (!stream) return null

    let video = screenPreviewRef.current
    let temporaryVideo = null
    if (!video) {
      temporaryVideo = document.createElement('video')
      temporaryVideo.muted = true
      temporaryVideo.playsInline = true
      temporaryVideo.style.position = 'fixed'
      temporaryVideo.style.left = '-10000px'
      temporaryVideo.style.top = '0'
      temporaryVideo.style.width = '1px'
      temporaryVideo.style.height = '1px'
      temporaryVideo.style.opacity = '0'
      temporaryVideo.style.pointerEvents = 'none'
      document.body.appendChild(temporaryVideo)
      video = temporaryVideo
    }

    if (video.srcObject !== stream) {
      video.srcObject = stream
    }
    await video.play().catch(() => {})

    const startedAt = Date.now()
    while ((video.readyState < 2 || !video.videoWidth || !video.videoHeight) && Date.now() - startedAt < 1800) {
      await new Promise((resolve) => window.setTimeout(resolve, 120))
    }

    const width = video.videoWidth || 1280
    const height = video.videoHeight || 720
    if (!width || !height || video.readyState < 2) {
      temporaryVideo?.remove()
      return null
    }

    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const context = canvas.getContext('2d')
    if (!context) {
      temporaryVideo?.remove()
      return null
    }
    context.drawImage(video, 0, 0, width, height)
    const frame = canvas.toDataURL('image/jpeg', 0.82)
    temporaryVideo?.remove()
    return frame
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
        'Live shared screen frame captured successfully. Use this screen evidence directly. Do not say you cannot see the screen unless the frame is unavailable.',
        vision.extracted_text ? `Visible screen text: ${vision.extracted_text}` : '',
        vision.error_message && vision.error_message !== vision.extracted_text ? `Screen issue guess: ${vision.error_message}` : '',
        vision.severity ? `Screen severity: ${vision.severity}` : '',
        vision.fix ? `Screen fix hint: ${vision.fix}` : '',
        !vision.extracted_text && !vision.error_message ? 'Screen frame is visible, but no readable text or specific issue was extracted from it yet.' : '',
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

  async function handleRerunMessage(messageId) {
    const message = messagesRef.current.find((item) => item.id === messageId)
    if (!message?.text || loadingRef.current) return
    await sendQuestion(message.text, { fromVoice: false })
  }

  function handleReadMessage(messageId) {
    const message = messagesRef.current.find((item) => item.id === messageId)
    if (!message?.text) return
    if (speakingMessageId === messageId || speaking) {
      stopSpeaking()
      return
    }
    setSpeakingMessageId(messageId)
    void speakReply(message.text, { force: true })
  }

  function MessageActionButton({
    children,
    label,
    onClick,
    disabled = false,
    tone = 'neutral',
  }) {
  const toneClasses = {
      neutral: 'border-[#1E2433] text-[#8892A4] bg-[#0C1017] hover:text-[#E8ECF4] hover:border-[#2A3244]',
      blue: 'border-[#3B82F6]/30 text-[#93C5FD] bg-[#3B82F6]/10 hover:bg-[#3B82F6]/20',
      yellow: 'border-[#FFD166]/30 text-[#FFD166] bg-[#FFD166]/10 hover:bg-[#FFD166]/20',
      red: 'border-[#FF4D4D]/30 text-[#FF8080] bg-[#FF4D4D]/10 hover:bg-[#FF4D4D]/20',
      teal: 'border-[#00F5D4]/25 text-[#8FFFEF] bg-[#00F5D4]/8 hover:bg-[#00F5D4]/14',
    }

    return (
      <button
        onClick={onClick}
        disabled={disabled}
        aria-label={label}
        title={label}
        className={`group/action relative grid h-7 w-7 shrink-0 place-items-center rounded-lg border p-0 text-[10px] font-mono leading-none transition-[background-color,border-color,color,opacity,box-shadow,transform] duration-150 hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-50 [&>svg]:block [&>svg]:shrink-0 ${toneClasses[tone] || toneClasses.neutral}`}
      >
        {children}
        <span className="pointer-events-none absolute bottom-full left-1/2 z-[150] mb-1.5 -translate-x-1/2 translate-y-1 rounded-lg border border-[#1E2433] bg-[#0B1018]/98 px-2 py-1 text-[10px] text-[#D8E2F1] opacity-0 shadow-[0_12px_28px_rgba(0,0,0,0.32)] backdrop-blur-xl transition-[opacity,transform] duration-150 group-hover/action:translate-y-0 group-hover/action:opacity-100">
          {label}
        </span>
      </button>
    )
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
    const previousMessage = messages[index - 1]

    if (target.role === 'user' && nextMessage?.role === 'assistant' && nextMessage.issueText === target.text) {
      deleteIds.add(nextMessage.id)
    }

    if (target.role === 'assistant' && previousMessage?.role === 'user' && target.issueText === previousMessage.text) {
      deleteIds.add(previousMessage.id)
    }

    setMessages((prev) => {
      const filtered = prev.filter((message) => !deleteIds.has(message.id))
      return filtered.length > 0 ? filtered : defaultMessages()
    })
    showNotification(deleteIds.size > 1 ? 'Removed that prompt and response.' : 'Removed that chat message.')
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

  function handleClearAllChat() {
    stopSpeaking()
    clearVoiceSendTimer()
    setMessages(defaultMessages())
    setInput('')
    showNotification('Cleared the chat thread.')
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
      : inputFocused
        ? 'Describe the issue or task on this PC...'
        : ''
  const showAnimatedPlaceholder = !inputFocused && !input.trim() && !listening && !voiceBusy && !liveMode
  const liveVisualActive = listening || speaking || voiceBusy
  const voiceButtonDisabled = loading || voiceBusy || effectiveVoiceMode === 'none'
  const selectedVoiceEngineStatus = voiceEngineStatusMap[selectedVoiceEngine] || null
  const autoVoiceEngineReady = Object.entries(voiceEngineStatusMap)
    .some(([engine, status]) => engine !== 'auto' && engine !== 'browser' && Boolean(status?.available))
  const voiceReplyCapable = ttsSupported
    || Boolean(selectedVoiceEngineStatus?.available)
    || (selectedVoiceEngine === 'auto' && autoVoiceEngineReady)
  const providerLabel = activeAssistantProvider === 'openai'
    ? 'OpenAI'
    : activeAssistantProvider === 'gemini'
      ? 'Gemini'
      : activeAssistantProvider === 'online_db'
        ? 'Online DB'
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
      key: 'online_db',
      label: 'Online DB',
      summary: 'free web knowledge',
      accent: 'rgba(56, 189, 248, 0.92)',
      border: 'rgba(56, 189, 248, 0.22)',
      background: 'rgba(56, 189, 248, 0.08)',
      status: availableProviders.online_db,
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
    ? 'flex h-full min-h-0 flex-1 flex-col overflow-hidden rounded-[30px] border border-[#1A2432] bg-[linear-gradient(180deg,rgba(14,18,26,0.98),rgba(9,12,18,0.98))] shadow-[0_24px_80px_rgba(0,0,0,0.32)] animate-slide-up'
    : 'flex h-full w-[440px] min-w-[440px] flex-col border-l border-[#1E2433] bg-[#0F1117] animate-slide-up'
  const shellHeaderWidth = embedded ? 'mx-auto w-full max-w-[1088px]' : ''
  const messagesWidth = embedded ? 'mx-auto w-full max-w-[1088px] space-y-5' : 'space-y-4'
  const composerWidth = embedded ? 'mx-auto w-full max-w-[1088px]' : ''
  const assistantHeadline = embedded ? 'Ctrl + You Chat' : 'Ctrl + You Assistant'
  const assistantSubtext = selectedProviderStatus?.available
    ? activeAssistantProvider === 'local'
      ? 'Local mode is ready for safe commands and fix flows.'
      : activeAssistantProvider === 'online_db'
        ? 'Online DB mode is ready for free web knowledge and live search actions.'
      : `${selectedProviderStatus.model} ready via ${providerLabel}`
    : (selectedProviderStatus?.message || assistantStatus.message)
  const modelOptions = [
    { value: 'auto', label: 'Auto' },
    { value: 'openai', label: availableProviders.openai?.model || 'OpenAI' },
    { value: 'gemini', label: availableProviders.gemini?.model || 'Gemini' },
    { value: 'online_db', label: availableProviders.online_db?.model || 'Online DB' },
    { value: 'local', label: 'Local' },
  ]

  return (
    <aside className={shellClasses}>
      <div className={`border-b border-[#1E2433] ${embedded ? 'bg-[#0A0F16]/70 backdrop-blur-sm' : ''}`}>
        <div className={`${shellHeaderWidth} flex items-center justify-between gap-3 px-4 py-3`}>
          <div className="flex min-w-0 items-center gap-3">
          <ProviderHeaderOrb provider={activeAssistantProvider} active={liveVisualActive} />
          <div className="min-w-0">
            <div className="text-sm font-display font-semibold text-[#E8ECF4]">{assistantHeadline}</div>
            <div className="text-[10px] font-mono text-[#4A5568] truncate">
              {assistantSubtext}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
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
            className={`group/header-action inline-flex h-9 w-9 items-center justify-center gap-2 overflow-hidden rounded-xl border text-[11px] font-mono leading-none transition-[width,border-color,background-color,color,box-shadow] duration-200 hover:w-[152px] disabled:cursor-not-allowed disabled:opacity-40 [&>svg]:block ${
              voiceRepliesEnabled
                ? 'border-[#3B82F6]/30 bg-[#3B82F6]/10 text-[#93C5FD] hover:bg-[#3B82F6]/16'
                : 'border-[#1E2433] bg-[#10141D] text-[#8892A4] hover:border-[#3B82F6]/30 hover:text-[#E8ECF4]'
            }`}
            title={voiceRepliesEnabled ? 'Voice replies on' : 'Voice replies off'}
          >
            {voiceRepliesEnabled ? <Volume2 size={13} className="shrink-0" /> : <VolumeX size={13} className="shrink-0" />}
            <span className="max-w-0 overflow-hidden whitespace-nowrap text-left opacity-0 transition-[max-width,opacity] duration-200 group-hover/header-action:max-w-[112px] group-hover/header-action:opacity-100">
              Voice replies
            </span>
          </button>
          <button
            onClick={handleClearAllChat}
            className="group/header-action inline-flex h-9 w-9 items-center justify-center gap-2 overflow-hidden rounded-xl border border-[#1E2433] bg-[#10141D] text-[11px] font-mono leading-none text-[#8892A4] transition-[width,border-color,background-color,color,box-shadow] duration-200 hover:w-[136px] hover:border-[#FF4D4D]/35 hover:bg-[#FF4D4D]/10 hover:text-[#FFA3A3] hover:shadow-[0_0_18px_rgba(255,77,77,0.12)] [&>svg]:block"
            title="Clear all chat messages"
          >
            <Trash2 size={13} className="shrink-0" />
            <span className="max-w-0 overflow-hidden whitespace-nowrap text-left opacity-0 transition-[max-width,opacity] duration-200 group-hover/header-action:max-w-[92px] group-hover/header-action:opacity-100">
              Clear chat
            </span>
          </button>
          {onClose && (
            <button onClick={onClose} className="text-[#4A5568] hover:text-[#E8ECF4] transition-colors">
              <X size={15} />
            </button>
          )}
        </div>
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
              <label className="assistant-panel-select">
                <span className="assistant-panel-select-label">Model route</span>
                <div className="assistant-panel-select-shell">
                  <select
                    value={assistantPreference}
                    onChange={(event) => setAssistantPreference(event.target.value)}
                    className="assistant-panel-select-input"
                    title={selectedProviderStatus?.message || 'Choose the assistant provider'}
                  >
                    <option value="auto" className="bg-[#121722] text-[#E8ECF4]">Auto</option>
                    <option value="openai" className="bg-[#121722] text-[#E8ECF4]">OpenAI</option>
                    <option value="gemini" className="bg-[#121722] text-[#E8ECF4]">Gemini</option>
                    <option value="online_db" className="bg-[#121722] text-[#E8ECF4]">Online DB</option>
                    <option value="local" className="bg-[#121722] text-[#E8ECF4]">Local</option>
                  </select>
                  <ChevronDown size={13} className="pointer-events-none text-[#6D7A90]" />
                </div>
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
            <span className={`px-2 py-1 rounded-full border ${activeAssistantProvider === 'openai' ? 'border-[#3B82F6]/30 bg-[#3B82F6]/10 text-[#93C5FD]' : activeAssistantProvider === 'gemini' ? 'border-[#00F5D4]/30 bg-[#00F5D4]/10 text-[#B7FFF5]' : activeAssistantProvider === 'online_db' ? 'border-[#38BDF8]/30 bg-[#38BDF8]/10 text-[#7DD3FC]' : 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFD166]'}`}>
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

        <div className="assistant-message-scroll min-h-0 flex-1 overflow-y-auto px-4 py-5">
        <div className={messagesWidth}>
        {messages.map((message, messageIndex) => {
          const isPinnedIntroMessage = messageIndex === 0
            && message.role === 'assistant'
            && message.provider === 'local'
            && (
              message.issueSignature === 'assistant_overview'
              || message.issueSignature === 'general_support'
              || String(message.text || '').startsWith('Tell me what is wrong or what you want the PC to do.')
            )

          return (
          <div key={message.id} className={`flex gap-2 ${message.role === 'user' ? 'justify-end' : ''}`}>
            {message.role !== 'user' && (
              <AssistantAvatar provider={message.provider} />
            )}

            <div className={`relative max-w-[90%] rounded-lg px-3 py-2 text-xs leading-relaxed font-body ${message.role === 'assistant'
              ? 'bg-[#161A24] border border-[#1E2433] text-[#E8ECF4]'
              : 'bg-[#3B82F6]/10 border border-[#3B82F6]/20 text-[#E8ECF4] text-right'
            } ${message.role === 'assistant' && !isPinnedIntroMessage ? 'min-h-[104px] pb-12 pr-12' : ''}`}
            >
              {!isPinnedIntroMessage && message.role === 'assistant' && (
                <div className="absolute right-2 top-2">
                  <MessageActionButton
                    label="Copy"
                    onClick={() => handleCopyMessage(message.id)}
                  >
                    <Copy size={12} />
                  </MessageActionButton>
                </div>
              )}

              <MessageFormattedText text={message.text} />

              {message.manualSteps?.length > 0 && (
                <div className="mt-3 space-y-1.5">
                  {message.manualSteps.map((step, stepIndex) => (
                    <div key={`${message.id}-step-${stepIndex}`} className="text-[11px] text-[#8892A4] flex gap-2">
                      <span className="text-[#00F5D4]">-</span>
                      <MessageFormattedText text={step} inline className="flex-1 min-w-0" />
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

              {!isPinnedIntroMessage && (
                <div className={`mt-3 flex items-center gap-2 flex-wrap ${message.role === 'user' ? 'justify-end' : 'justify-between'} ${message.role === 'assistant' ? 'absolute bottom-2 left-3 right-3' : ''}`}>
                  {message.role === 'user' && (
                    <>
                      <MessageActionButton
                        label="Rerun"
                        onClick={() => handleRerunMessage(message.id)}
                        disabled={loading}
                        tone="teal"
                      >
                        <RotateCcw size={12} />
                      </MessageActionButton>
                      <MessageActionButton
                        label="Edit"
                        onClick={() => handleEditMessage(message.id)}
                        tone="blue"
                      >
                        <Pencil size={12} />
                      </MessageActionButton>
                    </>
                  )}

                  {message.role === 'assistant' && (
                    <>
                      <div className="flex items-center gap-2">
                        <MessageActionButton
                          label={speakingMessageId === message.id || speaking ? 'Stop voice' : 'Read aloud'}
                          onClick={() => handleReadMessage(message.id)}
                          tone="blue"
                        >
                          {speakingMessageId === message.id || speaking ? <VolumeX size={12} /> : <Volume2 size={12} />}
                        </MessageActionButton>
                      </div>
                      <div className="ml-auto flex items-center gap-2">
                        {message.issueText && (
                          <MessageActionButton
                            label={message.responseFeedbackGiven ? 'Feedback saved' : "Didn't like this response"}
                            onClick={() => handleResponseDislike(message.id)}
                            disabled={message.responseFeedbackGiven}
                            tone="yellow"
                          >
                            <ThumbsDown size={12} />
                          </MessageActionButton>
                        )}
                        <MessageActionButton
                          label="Remove"
                          onClick={() => handleDeleteMessage(message.id)}
                          tone="red"
                        >
                          <Trash2 size={12} />
                        </MessageActionButton>
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>

            {message.role === 'user' && (
              <UserAvatar avatarDataUrl={avatarDataUrl} />
            )}
          </div>
          )
        })}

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
        {composerHint && (
          <div className="voice-composer-status">
            {composerHint}
          </div>
        )}
        <div className={`voice-composer-shell ${liveVisualActive ? 'voice-active' : ''} ${listening ? 'voice-listening' : ''} ${speaking ? 'voice-speaking' : ''}`}>
          <label className="assistant-model-select">
            <span className="assistant-model-label">Model</span>
            <div className="relative">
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
              <ChevronDown size={14} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[#6D7A90]" />
            </div>
          </label>

          <div className="relative min-w-0 flex-1">
            {showAnimatedPlaceholder && (
              <div className="pointer-events-none absolute inset-y-0 left-1 right-2 flex items-center overflow-hidden text-sm text-[#4A5568]">
                <span key={exampleIndex} className="composer-example-cycle">
                  Try: {COMPOSER_EXAMPLES[exampleIndex]}
                </span>
              </div>
            )}
            <input
              type="text"
              value={input}
              onFocus={() => setInputFocused(true)}
              onBlur={() => setInputFocused(false)}
              onChange={(event) => {
                if (voiceSendTimerRef.current) {
                  clearVoiceSendTimer()
                  setLiveStatus('Voice draft captured in the input. Edit it or press send when ready.')
                }
                setInput(event.target.value)
              }}
              onKeyDown={(event) => event.key === 'Enter' && handleSend()}
              placeholder={inputPlaceholder}
              className="relative z-[2] w-full min-w-0 bg-transparent px-1 py-2.5 text-sm font-body text-[#E8ECF4] placeholder-[#4A5568] outline-none"
            />
          </div>

          <button
            onClick={handleToggleLiveMode}
            className={`h-10 rounded-xl border flex items-center justify-center gap-2 text-[11px] font-mono leading-none transition-[width,border-color,background-color,color] duration-200 ${
              liveMode
                ? 'w-[100px] bg-[#06D6A0]/10 border-[#06D6A0]/30 text-[#06D6A0]'
                : 'w-10 bg-[#121722] border-[#1E2433] text-[#8892A4] hover:border-[#00F5D4]/30 hover:text-[#00F5D4]'
            }`}
            title={liveMode ? 'Turn Go Live off' : 'Turn Go Live on'}
          >
            <Sparkles size={13} className="shrink-0" />
            {liveMode && <span className="whitespace-nowrap">Live On</span>}
          </button>

          <button
            onClick={() => {
              if (screenSharing) {
                stopScreenShare()
              } else {
                void startScreenShare()
              }
            }}
            className={`h-10 rounded-xl border flex items-center justify-center gap-2 text-[11px] font-mono leading-none transition-[width,border-color,background-color,color] duration-200 ${
              screenSharing
                ? 'w-[108px] bg-[#A855F7]/10 border-[#A855F7]/30 text-[#D8B4FE]'
                : 'w-10 bg-[#121722] border-[#1E2433] text-[#8892A4] hover:border-[#A855F7]/30 hover:text-[#D8B4FE]'
            }`}
            title={screenSharing ? 'Stop screen sharing' : 'Share screen'}
          >
            <Monitor size={13} className="shrink-0" />
            {screenSharing && <span className="whitespace-nowrap">Stop Share</span>}
          </button>

          <button
            onClick={() => {
              if (listening) {
                stopListening({ keepLive: liveModeRef.current })
              } else {
                void startListening({ autoSend: true, keepLive: liveModeRef.current })
              }
            }}
            disabled={voiceButtonDisabled}
            className={`voice-mic-button w-10 h-10 rounded-xl border flex items-center justify-center transition-[border-color,background-color,color,box-shadow,transform] disabled:opacity-40 disabled:cursor-not-allowed ${
              listening
                ? 'mic-listening bg-[#00F5D4]/10 border-[#00F5D4]/40 text-[#9FFFF3]'
                : 'bg-[#121722] border-[#1E2433] text-[#8892A4] hover:border-[#00F5D4]/30 hover:text-[#00F5D4]'
            }`}
            style={{ '--mic-level': listening ? Math.max(0.08, Math.min(1, micLevel || 0)) : 0 }}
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
