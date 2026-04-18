import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import {
  clearHistory as clearHistoryRequest,
  deleteHistoryEntry as deleteHistoryEntryRequest,
  getAssistantStatus,
  getHealth,
  getHistory,
} from './api'

const AppContext = createContext(null)
const CURRENT_ANALYSIS_STORAGE_KEY = 'ctrl-you.current-analysis'
const ASSISTANT_PROVIDER_STORAGE_KEY = 'ctrl-you.assistant-provider'
const NOTIFICATIONS_STORAGE_KEY = 'ctrl-you.notifications'
const SUPPORTED_ASSISTANT_PROVIDERS = ['auto', 'openai', 'gemini', 'local']

const DEFAULT_STATUS = {
  online: false,
  database: 'offline',
  analysesCount: 0,
  fixesApplied: 0,
  timestamp: null,
}

const DEFAULT_ASSISTANT_STATUS = {
  available: false,
  provider: 'local',
  message: 'Assistant not checked yet.',
  model: 'local-fallback',
  preferred_provider: 'auto',
  providers: {},
}

function readStoredAnalysis() {
  if (typeof window === 'undefined') return null

  try {
    const raw = window.localStorage.getItem(CURRENT_ANALYSIS_STORAGE_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function readStoredAssistantPreference() {
  if (typeof window === 'undefined') return 'auto'

  try {
    const raw = window.localStorage.getItem(ASSISTANT_PROVIDER_STORAGE_KEY)
    return SUPPORTED_ASSISTANT_PROVIDERS.includes(raw) ? raw : 'auto'
  } catch {
    return 'auto'
  }
}

function readStoredNotifications() {
  if (typeof window === 'undefined') return []

  try {
    const raw = window.localStorage.getItem(NOTIFICATIONS_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.slice(0, 40) : []
  } catch {
    return []
  }
}

function mergeAnalysisRecord(previous, incoming) {
  if (!incoming) return previous || null
  if (!previous) return incoming

  return {
    ...previous,
    ...incoming,
    source: incoming.source || previous.source || 'text',
    extractedText: incoming.extractedText || previous.extractedText || '',
    targetExecutablePath: incoming.targetExecutablePath || previous.targetExecutablePath || '',
    preferredFixMode: incoming.preferredFixMode || previous.preferredFixMode || '',
    shortcutContext: incoming.shortcutContext || previous.shortcutContext || null,
    resources: Array.isArray(incoming.resources) && incoming.resources.length > 0
      ? incoming.resources
      : (previous.resources || []),
  }
}

export function AppProvider({ children }) {
  const [history, setHistory] = useState([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [currentAnalysis, setCurrentAnalysisState] = useState(() => readStoredAnalysis())
  const [assistantPreference, setAssistantPreferenceState] = useState(() => readStoredAssistantPreference())
  const [notification, setNotification] = useState(null)
  const [notifications, setNotifications] = useState(() => readStoredNotifications())
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [backendStatus, setBackendStatus] = useState(DEFAULT_STATUS)
  const [assistantStatus, setAssistantStatus] = useState(DEFAULT_ASSISTANT_STATUS)
  const [refreshTick, setRefreshTick] = useState(0)
  const timeoutRef = useRef(null)
  const assistantPreferenceRef = useRef(assistantPreference)

  const setCurrentAnalysis = useCallback((analysis) => {
    setCurrentAnalysisState(analysis || null)
  }, [])

  const setAssistantPreference = useCallback((value) => {
    setAssistantPreferenceState(SUPPORTED_ASSISTANT_PROVIDERS.includes(value) ? value : 'auto')
  }, [])

  const refreshHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const items = await getHistory()
      setHistory(items)
      setCurrentAnalysisState((previous) => {
        if (!previous || previous.id < 0) return previous

        const refreshed = items.find((item) => item.id === previous.id)
        return mergeAnalysisRecord(previous, refreshed)
      })
      setHistoryError('')
    } catch (error) {
      setHistoryError(error.message || 'Unable to load history')
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  const checkBackend = useCallback(async () => {
    try {
      const health = await getHealth()
      setBackendStatus({
        online: health.status === 'ok',
        database: health.database,
        analysesCount: health.analyses_count,
        fixesApplied: health.fixes_applied,
        timestamp: health.timestamp,
      })
      return true
    } catch {
      setBackendStatus(DEFAULT_STATUS)
      return false
    }
  }, [])

  const checkAssistant = useCallback(async (providerPreference) => {
    const selectedProvider = SUPPORTED_ASSISTANT_PROVIDERS.includes(providerPreference)
      ? providerPreference
      : assistantPreferenceRef.current
    try {
      const status = await getAssistantStatus(selectedProvider)
      setAssistantStatus(status)
      return status
    } catch {
      const fallback = { ...DEFAULT_ASSISTANT_STATUS, preferred_provider: selectedProvider }
      setAssistantStatus(fallback)
      return fallback
    }
  }, [])

  const showNotification = useCallback((msg, type = 'success') => {
    if (timeoutRef.current) {
      window.clearTimeout(timeoutRef.current)
    }

    const entry = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      msg,
      type,
      timestamp: new Date().toISOString(),
      read: notificationsOpen,
    }

    setNotification({ msg, type })
    setNotifications((prev) => [entry, ...prev].slice(0, 40))
    timeoutRef.current = window.setTimeout(() => setNotification(null), 3500)
  }, [notificationsOpen])

  const markNotificationsRead = useCallback(() => {
    setNotifications((prev) => prev.map((item) => (item.read ? item : { ...item, read: true })))
  }, [])

  const toggleNotifications = useCallback(() => {
    setNotificationsOpen((prev) => {
      const next = !prev
      if (next) {
        markNotificationsRead()
      }
      return next
    })
  }, [markNotificationsRead])

  const closeNotifications = useCallback(() => {
    setNotificationsOpen(false)
  }, [])

  const dismissNotificationItem = useCallback((id) => {
    setNotifications((prev) => prev.filter((item) => item.id !== id))
  }, [])

  const clearNotificationHistory = useCallback(() => {
    setNotifications([])
    setNotificationsOpen(false)
  }, [])

  const refreshEverything = useCallback(async ({ silent = false } = {}) => {
    const [backendResult, assistantResult, historyResult] = await Promise.allSettled([
      checkBackend(),
      checkAssistant(assistantPreferenceRef.current),
      refreshHistory(),
    ])

    setRefreshTick((value) => value + 1)

    if (!silent) {
      const backendOkay = backendResult.status === 'fulfilled' && backendResult.value
      const assistantValue = assistantResult.status === 'fulfilled' ? assistantResult.value : null
      const assistantOkay = Boolean(
        assistantValue
        && (
          assistantValue.provider !== 'local'
          || assistantPreferenceRef.current === 'local'
        )
      )
      if (backendOkay) {
        showNotification(
          assistantOkay ? 'System state refreshed.' : 'Backend refreshed. Assistant is using local fallback mode.',
          assistantOkay ? 'success' : 'error',
        )
      } else if (historyResult.status === 'fulfilled') {
        showNotification('History refreshed, but the backend is still offline.', 'error')
      } else {
        showNotification('Refresh could not reach the backend.', 'error')
      }
    }
  }, [checkAssistant, checkBackend, refreshHistory, showNotification])

  useEffect(() => {
    let cancelled = false
    let warmupAttempts = 0

    async function bootstrap() {
      const online = await checkBackend()
      await checkAssistant(assistantPreferenceRef.current)
      if (online && !cancelled) {
        await refreshHistory()
      } else if (!cancelled) {
        await refreshHistory()
      }
    }

    bootstrap()

    const warmupId = window.setInterval(async () => {
      warmupAttempts += 1
      const online = await checkBackend()
      await checkAssistant(assistantPreferenceRef.current)
      if (online && !cancelled) {
        await refreshHistory()
        window.clearInterval(warmupId)
        return
      }
      if (warmupAttempts >= 15) {
        window.clearInterval(warmupId)
      }
    }, 2000)

    const intervalId = window.setInterval(() => {
      checkBackend()
      checkAssistant(assistantPreferenceRef.current)
    }, 10000)

    return () => {
      cancelled = true
      window.clearInterval(warmupId)
      window.clearInterval(intervalId)
    }
  }, [checkAssistant, checkBackend, refreshHistory])

  useEffect(() => {
    assistantPreferenceRef.current = assistantPreference
  }, [assistantPreference])

  useEffect(() => {
    if (typeof window === 'undefined') return

    try {
      window.localStorage.setItem(ASSISTANT_PROVIDER_STORAGE_KEY, assistantPreference)
    } catch {
      // Ignore storage errors.
    }

    checkAssistant(assistantPreference)
  }, [assistantPreference, checkAssistant])

  useEffect(() => {
    if (typeof window === 'undefined') return

    try {
      window.localStorage.setItem(NOTIFICATIONS_STORAGE_KEY, JSON.stringify(notifications.slice(0, 40)))
    } catch {
      // Ignore storage errors.
    }
  }, [notifications])

  const prependHistoryEntry = useCallback((entry) => {
    setHistory((prev) => {
      const existing = prev.find((item) => item.id === entry.id)
      const merged = mergeAnalysisRecord(existing, entry)
      return [merged, ...prev.filter((item) => item.id !== entry.id)]
    })
  }, [])

  const removeHistoryEntry = useCallback(async (id) => {
    if (id < 0) {
      setHistory((prev) => prev.filter((item) => item.id !== id))
      setCurrentAnalysisState((prev) => (prev?.id === id ? null : prev))
      return
    }

    await deleteHistoryEntryRequest(id)
    setHistory((prev) => prev.filter((item) => item.id !== id))
    setCurrentAnalysisState((prev) => (prev?.id === id ? null : prev))
  }, [])

  const clearHistory = useCallback(async () => {
    await clearHistoryRequest()
    setHistory([])
    setCurrentAnalysisState(null)
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined') return

    try {
      if (currentAnalysis) {
        window.localStorage.setItem(CURRENT_ANALYSIS_STORAGE_KEY, JSON.stringify(currentAnalysis))
      } else {
        window.localStorage.removeItem(CURRENT_ANALYSIS_STORAGE_KEY)
      }
    } catch {
      // Ignore storage errors so the app keeps working in restricted environments.
    }
  }, [currentAnalysis])

  useEffect(() => {
    return () => {
      if (timeoutRef.current) {
        window.clearTimeout(timeoutRef.current)
      }
    }
  }, [])

  return (
    <AppContext.Provider value={{
      history,
      historyLoading,
      historyError,
      refreshHistory,
      removeHistoryEntry,
      clearHistory,
      prependHistoryEntry,
      currentAnalysis,
      setCurrentAnalysis,
      assistantPreference,
      setAssistantPreference,
      notification,
      notifications,
      notificationsOpen,
      toggleNotifications,
      closeNotifications,
      dismissNotificationItem,
      clearNotificationHistory,
      markNotificationsRead,
      showNotification,
      backendStatus,
      checkBackend,
      assistantStatus,
      checkAssistant,
      refreshEverything,
      refreshTick,
    }}>
      {children}
      {notification && (
        <div className={`fixed bottom-6 right-6 z-50 flex items-center gap-3 px-4 py-3 rounded-lg border text-sm font-mono animate-slide-up
          ${notification.type === 'success'
            ? 'bg-[#06D6A0]/10 border-[#06D6A0]/30 text-[#06D6A0]'
            : 'bg-[#FF4D4D]/10 border-[#FF4D4D]/30 text-[#FF4D4D]'
          }`}
        >
          <span>{notification.type === 'success' ? 'OK' : 'ERR'}</span>
          {notification.msg}
        </div>
      )}
    </AppContext.Provider>
  )
}

export function useApp() {
  const ctx = useContext(AppContext)
  if (!ctx) throw new Error('useApp must be used within AppProvider')
  return ctx
}
