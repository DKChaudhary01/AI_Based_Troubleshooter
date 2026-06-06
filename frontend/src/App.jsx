import React, { useEffect, useState } from 'react'
import { HashRouter as Router, Routes, Route, Navigate, useLocation, useNavigate } from 'react-router-dom'
import Sidebar from './components/Sidebar'
import { NAV_ITEMS } from './components/Sidebar'
import SettingsModal from './components/SettingsModal'
import TopBar from './components/TopBar'
import Dashboard from './pages/Dashboard'
import ErrorAnalyzer from './pages/ErrorAnalyzer'
import AutoFix from './pages/AutoFix'
import SystemInfo from './pages/SystemInfo'
import History from './pages/History'
import Optimizer from './pages/Optimizer'
import DriverBooster from './pages/DriverBooster'
import EventViewer from './pages/EventViewer'
import Toolkit from './pages/Toolkit'
import AIChat from './components/AIChat'
import { AppProvider, useApp } from './utils/AppContext'
import {
  DEFAULT_VOICE_ENGINE,
  DEFAULT_VOICE_PROFILE,
  normalizeVoiceEngine,
  normalizeVoiceProfile,
} from './utils/voiceProfiles'

const SHELL_PREFS_STORAGE_KEY = 'ctrl-you.shell-layout.v1'
const APP_SETTINGS_STORAGE_KEY = 'ctrl-you.app-settings.v1'
const SHORTCUT_LAYOUT_VERSION = 6
const SESSION_BOOT_REDIRECT_KEY = 'ctrl-you.session-booted'
const DEFAULT_SHORTCUT_BINDINGS = {
  ...Object.fromEntries(NAV_ITEMS.map((item) => [item.to, item.shortcut])),
  capture: 'u',
  sidebarToggle: '`',
  settings: 'shift+s',
  voiceRepliesToggle: 'shift+r',
  readLastResponse: 'alt+r',
}
const VALID_ROUTES = NAV_ITEMS.map((item) => item.to)

function shortcutMatches(binding, event, key) {
  const value = String(binding || '').toLowerCase().trim()
  const parts = value.split('+').map((part) => part.trim()).filter(Boolean)
  const wantsShift = parts.includes('shift')
  const wantsAlt = parts.includes('alt')
  const wantedKey = parts[parts.length - 1] || value
  return key === wantedKey && Boolean(event.shiftKey) === wantsShift
    && Boolean(event.altKey) === wantsAlt
}

function isPackagedDesktopApp() {
  return typeof window !== 'undefined' && ('__TAURI__' in window || '__TAURI_INTERNALS__' in window || '__TAURI_IPC__' in window)
}

async function getTauriEventApi() {
  return import('@tauri-apps/api/event')
}

function buildShortcutCaptureState(capture) {
  return {
    shortcutCapture: {
      ...capture,
      requestedAt: capture?.requestedAt || Date.now(),
      note: capture?.note || 'Screenshot captured from the active window by Ctrl+U.',
      mimeType: capture?.mimeType || 'image/png',
      name: capture?.name || 'Active window',
    },
  }
}

function waitForVideoFrame(video) {
  return new Promise((resolve, reject) => {
    if (video.readyState >= 2 && video.videoWidth && video.videoHeight) {
      resolve()
      return
    }

    let done = false
    const timeoutId = window.setTimeout(() => {
      if (done) return
      done = true
      cleanup()
      if (video.videoWidth && video.videoHeight) {
        resolve()
      } else {
        reject(new Error('The selected window was not ready for capture yet.'))
      }
    }, 1200)

    function cleanup() {
      window.clearTimeout(timeoutId)
      video.removeEventListener('loadedmetadata', handleReady)
      video.removeEventListener('canplay', handleReady)
      video.removeEventListener('error', handleError)
    }

    function handleReady() {
      if (done) return
      done = true
      cleanup()
      resolve()
    }

    function handleError() {
      if (done) return
      done = true
      cleanup()
      reject(new Error('The selected window could not be prepared for capture.'))
    }

    video.addEventListener('loadedmetadata', handleReady)
    video.addEventListener('canplay', handleReady)
    video.addEventListener('error', handleError)
  })
}

async function captureAnalyzerScreenshot() {
  if (typeof window === 'undefined' || !window.navigator?.mediaDevices?.getDisplayMedia) {
    throw new Error('Window capture is not available in this desktop environment.')
  }

  const stream = await window.navigator.mediaDevices.getDisplayMedia({
    video: { frameRate: 1 },
    audio: false,
  })

  try {
    const [track] = stream.getVideoTracks()
    if (!track) {
      throw new Error('No window or screen was selected for capture.')
    }

    const video = document.createElement('video')
    video.srcObject = stream
    video.muted = true
    video.playsInline = true

    await waitForVideoFrame(video)
    await video.play().catch(() => {})
    if (video.readyState < 2) {
      await new Promise((resolve) => window.setTimeout(resolve, 180))
    }

    const width = video.videoWidth || 1440
    const height = video.videoHeight || 900
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const context = canvas.getContext('2d')
    if (!context) {
      throw new Error('The app could not prepare the screenshot canvas.')
    }

    context.drawImage(video, 0, 0, width, height)
    const settings = track.getSettings?.() || {}
    return {
      dataUrl: canvas.toDataURL('image/png'),
      mimeType: 'image/png',
      name: settings.displaySurface === 'window' ? 'Selected window' : 'Captured display',
      displaySurface: settings.displaySurface || 'unknown',
    }
  } catch (error) {
    const message = String(error?.message || error || '').toLowerCase()
    if (message.includes('permission') || message.includes('denied') || message.includes('cancel')) {
      throw new Error('Window capture was cancelled or blocked.')
    }
    throw error
  } finally {
    stream.getTracks().forEach((track) => track.stop())
  }
}

function readAppSettings() {
  if (typeof window === 'undefined') {
    return {
      defaultRoute: '/chat',
      shortcuts: { ...DEFAULT_SHORTCUT_BINDINGS },
      shortcutLayoutVersion: SHORTCUT_LAYOUT_VERSION,
      sidebarStartupCollapsed: true,
      voiceProfile: DEFAULT_VOICE_PROFILE,
      voiceEngine: DEFAULT_VOICE_ENGINE,
    }
  }

  try {
    const raw = window.localStorage.getItem(APP_SETTINGS_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : {}
    const shouldResetShortcuts = parsed?.shortcutLayoutVersion !== SHORTCUT_LAYOUT_VERSION
    const storedShortcuts = parsed?.shortcuts && typeof parsed.shortcuts === 'object'
      ? Object.fromEntries(
        Object.entries(parsed.shortcuts).filter(([key]) => ['capture', 'sidebarToggle', 'settings', 'voiceRepliesToggle', 'readLastResponse'].includes(key) || VALID_ROUTES.includes(key)),
      )
      : {}
    const normalizedDefaultRoute = VALID_ROUTES.includes(parsed?.defaultRoute) ? parsed.defaultRoute : '/chat'
    return {
      defaultRoute: normalizedDefaultRoute,
      shortcuts: {
        ...DEFAULT_SHORTCUT_BINDINGS,
        ...(shouldResetShortcuts ? {} : storedShortcuts),
      },
      shortcutLayoutVersion: SHORTCUT_LAYOUT_VERSION,
      sidebarStartupCollapsed: parsed?.sidebarStartupCollapsed !== false,
      voiceProfile: normalizeVoiceProfile(parsed?.voiceProfile),
      voiceEngine: normalizeVoiceEngine(parsed?.voiceEngine),
    }
  } catch {
    return {
      defaultRoute: '/chat',
      shortcuts: { ...DEFAULT_SHORTCUT_BINDINGS },
      shortcutLayoutVersion: SHORTCUT_LAYOUT_VERSION,
      sidebarStartupCollapsed: true,
      voiceProfile: DEFAULT_VOICE_PROFILE,
      voiceEngine: DEFAULT_VOICE_ENGINE,
    }
  }
}

function readShellPrefs() {
  if (typeof window === 'undefined') {
    return { sidebarCollapsed: false }
  }

  try {
    const raw = window.localStorage.getItem(SHELL_PREFS_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : {}
    return {
      sidebarCollapsed: Boolean(parsed?.sidebarCollapsed),
    }
  } catch {
    return { sidebarCollapsed: false }
  }
}

function PageShell({ children }) {
  return (
    <section className="flex min-h-0 min-w-0 flex-1 overflow-hidden rounded-[30px] border border-[#1A2432] bg-[linear-gradient(180deg,rgba(14,18,26,0.98),rgba(9,12,18,0.98))] shadow-[0_24px_80px_rgba(0,0,0,0.32)]">
      <div className="app-page-scroll min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden p-6">
        {children}
      </div>
    </section>
  )
}

function AppShell() {
  const { showNotification } = useApp()
  const location = useLocation()
  const navigate = useNavigate()
  const packagedDesktop = isPackagedDesktopApp()
  const storedPrefs = readShellPrefs()
  const storedSettings = readAppSettings()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    typeof storedSettings.sidebarStartupCollapsed === 'boolean'
      ? storedSettings.sidebarStartupCollapsed
      : storedPrefs.sidebarCollapsed,
  )
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [appSettings, setAppSettings] = useState(storedSettings)
  const shortcutRouteMap = Object.entries(appSettings.shortcuts || {})
    .filter(([route]) => VALID_ROUTES.includes(route))
    .reduce((acc, [route, key]) => {
      acc[String(key).toLowerCase()] = route
      return acc
    }, {})

  useEffect(() => {
    if (typeof window === 'undefined') return

    try {
      window.localStorage.setItem(SHELL_PREFS_STORAGE_KEY, JSON.stringify({
        sidebarCollapsed,
      }))
    } catch {
      // Ignore storage issues and keep layout usable.
    }
  }, [sidebarCollapsed])

  useEffect(() => {
    if (typeof window === 'undefined') return

    try {
      window.localStorage.setItem(APP_SETTINGS_STORAGE_KEY, JSON.stringify(appSettings))
    } catch {
      // Ignore storage issues and keep settings usable.
    }
  }, [appSettings])

  useEffect(() => {
    if (typeof window === 'undefined') return undefined

    const handleContextMenu = (event) => {
      event.preventDefault()
    }

    window.addEventListener('contextmenu', handleContextMenu)
    return () => window.removeEventListener('contextmenu', handleContextMenu)
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined') return
    if (window.sessionStorage.getItem(SESSION_BOOT_REDIRECT_KEY)) return

    window.sessionStorage.setItem(SESSION_BOOT_REDIRECT_KEY, '1')
    if (location.pathname !== appSettings.defaultRoute) {
      navigate(appSettings.defaultRoute, { replace: true })
    }
  }, [appSettings.defaultRoute, location.pathname, navigate])

  useEffect(() => {
    if (typeof window === 'undefined') return

    let captureInFlight = false

    const handleKeyDown = (event) => {
      if (event.defaultPrevented || event.repeat) return
      if (!event.ctrlKey && !event.metaKey) return

      const key = String(event.key || '').toLowerCase()
      if (shortcutMatches(appSettings.shortcuts?.settings || DEFAULT_SHORTCUT_BINDINGS.settings, event, key)) {
        event.preventDefault()
        setSettingsOpen(true)
        return
      }

      if (shortcutMatches(appSettings.shortcuts?.voiceRepliesToggle || DEFAULT_SHORTCUT_BINDINGS.voiceRepliesToggle, event, key)) {
        event.preventDefault()
        window.dispatchEvent(new CustomEvent('ctrl-you-toggle-voice-replies'))
        return
      }

      if (shortcutMatches(appSettings.shortcuts?.readLastResponse || DEFAULT_SHORTCUT_BINDINGS.readLastResponse, event, key)) {
        event.preventDefault()
        window.dispatchEvent(new CustomEvent('ctrl-you-read-last-response'))
        return
      }

      if (!event.shiftKey && !event.altKey && shortcutRouteMap[key]) {
        event.preventDefault()
        navigate(shortcutRouteMap[key])
        return
      }

      if (shortcutMatches(appSettings.shortcuts?.sidebarToggle || DEFAULT_SHORTCUT_BINDINGS.sidebarToggle, event, key)) {
        event.preventDefault()
        setSidebarCollapsed((value) => !value)
        return
      }

      if (!shortcutMatches(appSettings.shortcuts?.capture || DEFAULT_SHORTCUT_BINDINGS.capture, event, key)) return

      event.preventDefault()
      if (packagedDesktop) {
        return
      }

      if (captureInFlight) return
      captureInFlight = true
      showNotification('Choose the window or screen to capture. I will analyze one frame in Analyzer.')

      void captureAnalyzerScreenshot()
        .then((capture) => {
          navigate('/analyzer', {
            state: {
              shortcutCapture: {
                ...capture,
                requestedAt: Date.now(),
                note: capture.displaySurface === 'window'
                  ? 'Screenshot captured from the selected window.'
                  : 'Screenshot captured from the selected display. If you want only one app window, choose Window in the picker next time.',
              },
            },
          })
        })
        .catch((error) => {
          showNotification(error.message || 'Window capture could not start.', 'error')
        })
        .finally(() => {
          captureInFlight = false
        })
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [appSettings.shortcuts, navigate, packagedDesktop, shortcutRouteMap, showNotification])

  useEffect(() => {
    if (!packagedDesktop) return undefined

    let cancelled = false
    let unlistenCapture = null
    let unlistenError = null

    void getTauriEventApi()
      .then(async ({ listen }) => {
        if (cancelled) return

        unlistenCapture = await listen('global-shortcut-capture', (event) => {
          const capture = event.payload || {}
          if (!capture?.dataUrl) {
            showNotification('The active window capture returned no screenshot data.', 'error')
            return
          }

          navigate('/analyzer', {
            state: buildShortcutCaptureState(capture),
          })
        })

        unlistenError = await listen('global-shortcut-capture-error', (event) => {
          const message = event.payload?.message || 'The active window could not be captured.'
          showNotification(message, 'error')
        })
      })
      .catch(() => {
        // Keep browser/dev mode usable even if the Tauri event bridge is unavailable.
      })

    return () => {
      cancelled = true
      if (typeof unlistenCapture === 'function') {
        unlistenCapture()
      }
      if (typeof unlistenError === 'function') {
        unlistenError()
      }
    }
  }, [navigate, packagedDesktop, showNotification])

  function updateAppSettings(nextPartial) {
    setAppSettings((prev) => ({ ...prev, ...nextPartial }))
  }

  function updateShortcutBinding(target, nextKey) {
    setAppSettings((prev) => {
      const currentShortcuts = {
        ...DEFAULT_SHORTCUT_BINDINGS,
        ...(prev.shortcuts || {}),
      }
      const normalizedKey = String(nextKey || '').toLowerCase()
      const previousKey = currentShortcuts[target]
      const conflictingTarget = Object.entries(currentShortcuts)
        .find(([candidate, value]) => candidate !== target && String(value).toLowerCase() === normalizedKey)?.[0]

      const nextShortcuts = {
        ...currentShortcuts,
        [target]: normalizedKey,
      }

      if (conflictingTarget) {
        nextShortcuts[conflictingTarget] = previousKey
      }

      return {
        ...prev,
        shortcutLayoutVersion: SHORTCUT_LAYOUT_VERSION,
        shortcuts: nextShortcuts,
      }
    })
  }

  return (
    <>
      <div className="scanlines" />

      <div className="flex h-screen w-screen overflow-hidden bg-[#06090E] bg-grid text-[#E8ECF4]">
        <Sidebar
          collapsed={sidebarCollapsed}
          onToggleCollapse={() => setSidebarCollapsed((value) => !value)}
          onOpenSettings={() => setSettingsOpen(true)}
          shortcutBindings={appSettings.shortcuts}
        />

        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          <TopBar />

          <div className="flex min-h-0 min-w-0 flex-1 overflow-hidden p-4">
            <main className="flex min-w-0 flex-1 overflow-hidden">
              <Routes>
                <Route path="/" element={<Navigate to="/chat" replace />} />
                <Route
                  path="/chat"
                  element={<AIChat embedded appSettings={appSettings} updateAppSettings={updateAppSettings} />}
                />
                <Route path="/dashboard" element={<PageShell><Dashboard /></PageShell>} />
                <Route path="/analyzer" element={<PageShell><ErrorAnalyzer /></PageShell>} />
                <Route path="/autofix" element={<PageShell><AutoFix /></PageShell>} />
                <Route path="/system" element={<PageShell><SystemInfo /></PageShell>} />
                <Route path="/toolkit" element={<PageShell><Toolkit /></PageShell>} />
                <Route path="/history" element={<PageShell><History /></PageShell>} />
                <Route path="/optimizer" element={<PageShell><Optimizer /></PageShell>} />
                <Route path="/driver-booster" element={<PageShell><DriverBooster /></PageShell>} />
                <Route path="/event-viewer" element={<PageShell><EventViewer /></PageShell>} />
              </Routes>
            </main>
          </div>
        </div>
      </div>

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        appSettings={appSettings}
        updateAppSettings={updateAppSettings}
        updateShortcutBinding={updateShortcutBinding}
      />
    </>
  )
}

export default function App() {
  return (
    <AppProvider>
      <Router>
        <AppShell />
      </Router>
    </AppProvider>
  )
}
