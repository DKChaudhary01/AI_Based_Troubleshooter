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

export function AppProvider({ children }) {
  const [history, setHistory] = useState([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [currentAnalysis, setCurrentAnalysisState] = useState(() => readStoredAnalysis())
  const [notification, setNotification] = useState(null)
  const [backendStatus, setBackendStatus] = useState(DEFAULT_STATUS)
  const [assistantStatus, setAssistantStatus] = useState(DEFAULT_ASSISTANT_STATUS)
  const timeoutRef = useRef(null)

  const setCurrentAnalysis = useCallback((analysis) => {
    setCurrentAnalysisState(analysis || null)
  }, [])

  const refreshHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const items = await getHistory()
      setHistory(items)
      setCurrentAnalysisState((previous) => {
        if (!previous || previous.id < 0) return previous

        const refreshed = items.find((item) => item.id === previous.id)
        return refreshed || previous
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

  const checkAssistant = useCallback(async () => {
    try {
      const status = await getAssistantStatus()
      setAssistantStatus(status)
      return status
    } catch {
      setAssistantStatus(DEFAULT_ASSISTANT_STATUS)
      return DEFAULT_ASSISTANT_STATUS
    }
  }, [])

  useEffect(() => {
    refreshHistory()
    checkBackend()
    checkAssistant()

    const intervalId = window.setInterval(() => {
      checkBackend()
      checkAssistant()
    }, 10000)

    return () => window.clearInterval(intervalId)
  }, [checkAssistant, checkBackend, refreshHistory])

  const prependHistoryEntry = useCallback((entry) => {
    setHistory((prev) => [entry, ...prev.filter((item) => item.id !== entry.id)])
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

  const showNotification = useCallback((msg, type = 'success') => {
    if (timeoutRef.current) {
      window.clearTimeout(timeoutRef.current)
    }

    setNotification({ msg, type })
    timeoutRef.current = window.setTimeout(() => setNotification(null), 3500)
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
      notification,
      showNotification,
      backendStatus,
      checkBackend,
      assistantStatus,
      checkAssistant,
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
