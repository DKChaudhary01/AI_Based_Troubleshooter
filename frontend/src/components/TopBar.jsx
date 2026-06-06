import React, { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  RefreshCw,
  Trash2,
  UserCircle2,
  X,
} from 'lucide-react'
import { useApp } from '../utils/AppContext'

const PAGE_TITLES = {
  '/chat': { title: 'Assistant', subtitle: 'Talk to the app like a chatbot, then branch into fixes only when needed.' },
  '/dashboard': { title: 'Dashboard', subtitle: 'System overview and assistant health' },
  '/analyzer': { title: 'Issue Analyzer', subtitle: 'Parse text or screenshots into a guided diagnosis' },
  '/autofix': { title: 'Guided Fix Plan', subtitle: 'Review the safest remediation sequence' },
  '/system': { title: 'System Information', subtitle: 'Environment, runtime, and machine details' },
  '/driver-booster': { title: 'Driver Booster', subtitle: 'Driver health, hardware IDs, and official update paths' },
  '/history': { title: 'History', subtitle: 'Previous diagnoses, fixes, and assistant memory' },
  '/event-viewer': { title: 'Logs', subtitle: 'Persistent priority events across sessions' },
  '/optimizer': { title: 'Optimizer', subtitle: 'Free space, trim background load, and tidy stale app entries' },
}
const PROFILE_AVATAR_STORAGE_KEY = 'ctrl-you.profile-avatar.v1'

function readStoredAvatar() {
  if (typeof window === 'undefined') return ''
  try {
    return window.localStorage.getItem(PROFILE_AVATAR_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

function imageFileToAvatarDataUrl(file) {
  return new Promise((resolve, reject) => {
    if (!file?.type?.startsWith('image/')) {
      reject(new Error('Choose an image file for the profile picture.'))
      return
    }

    const reader = new FileReader()
    reader.onerror = () => reject(new Error('Could not read that image file.'))
    reader.onload = () => {
      const image = new Image()
      image.onerror = () => reject(new Error('Could not load that image file.'))
      image.onload = () => {
        const size = 256
        const canvas = document.createElement('canvas')
        canvas.width = size
        canvas.height = size
        const context = canvas.getContext('2d')
        if (!context) {
          reject(new Error('Could not prepare profile image.'))
          return
        }

        const scale = Math.max(size / image.width, size / image.height)
        const width = image.width * scale
        const height = image.height * scale
        const x = (size - width) / 2
        const y = (size - height) / 2
        context.drawImage(image, x, y, width, height)
        resolve(canvas.toDataURL('image/png'))
      }
      image.src = reader.result
    }
    reader.readAsDataURL(file)
  })
}

export default function TopBar() {
  const location = useLocation()
  const page = PAGE_TITLES[location.pathname] || { title: 'CTRL+YOU', subtitle: '' }
  const [time, setTime] = useState(new Date())
  const [checking, setChecking] = useState(false)
  const [avatarDataUrl, setAvatarDataUrl] = useState(() => readStoredAvatar())
  const [avatarDragActive, setAvatarDragActive] = useState(false)
  const {
    backendStatus,
    clearNotificationHistory,
    closeNotifications,
    dismissActiveNotification,
    dismissNotificationItem,
    notification,
    notifications,
    notificationsOpen,
    refreshEverything,
    showNotification,
    toggleNotifications,
  } = useApp()
  const notificationsRef = useRef(null)
  const avatarInputRef = useRef(null)

  useEffect(() => {
    const id = window.setInterval(() => setTime(new Date()), 1000)
    return () => window.clearInterval(id)
  }, [])

  useEffect(() => {
    if (!notificationsOpen) return undefined

    function handlePointerDown(event) {
      if (!notificationsRef.current?.contains(event.target)) {
        closeNotifications()
      }
    }

    window.addEventListener('mousedown', handlePointerDown)
    return () => window.removeEventListener('mousedown', handlePointerDown)
  }, [closeNotifications, notificationsOpen])

  async function refreshStatus() {
    if (checking) return
    setChecking(true)
    try {
      await refreshEverything()
    } finally {
      setChecking(false)
    }
  }

  async function updateAvatarFromFile(file) {
    try {
      const dataUrl = await imageFileToAvatarDataUrl(file)
      setAvatarDataUrl(dataUrl)
      window.localStorage.setItem(PROFILE_AVATAR_STORAGE_KEY, dataUrl)
      showNotification('Profile picture updated locally.')
    } catch (error) {
      showNotification(error.message || 'Could not update profile picture.', 'error')
    }
  }

  function handleAvatarInputChange(event) {
    const [file] = Array.from(event.target.files || [])
    event.target.value = ''
    if (file) {
      void updateAvatarFromFile(file)
    }
  }

  function handleAvatarDrop(event) {
    event.preventDefault()
    event.stopPropagation()
    setAvatarDragActive(false)
    const [file] = Array.from(event.dataTransfer?.files || [])
    if (file) {
      void updateAvatarFromFile(file)
    }
  }

  const unreadCount = notifications.filter((item) => !item.read).length
  const activeNotificationVisible = Boolean(notification) && !notificationsOpen
  const notificationTone = notification?.type === 'error'
    ? {
      border: 'border-[#FF6B6B]/35',
      panel: 'bg-[linear-gradient(180deg,rgba(29,11,16,0.98),rgba(17,10,13,0.96))]',
      header: 'border-[#FF6B6B]/18 bg-[#1C0F14]/94',
      arrow: 'border-[#FF6B6B]/35 bg-[#130C11]',
      iconWrap: 'border-[#FF6B6B]/24 bg-[#FF6B6B]/12 text-[#FF9A9A]',
      eyebrow: 'text-[#FF9A9A]',
      title: 'Needs attention',
    }
    : {
      border: 'border-[#00F5D4]/28',
      panel: 'bg-[linear-gradient(180deg,rgba(7,29,25,0.98),rgba(8,15,20,0.96))]',
      header: 'border-[#00F5D4]/14 bg-[#0A1719]/94',
      arrow: 'border-[#00F5D4]/28 bg-[#0D141A]',
      iconWrap: 'border-[#00F5D4]/18 bg-[#00F5D4]/10 text-[#8FFFEF]',
      eyebrow: 'text-[#8FFFEF]',
      title: 'Live update',
    }

  return (
    <header className="relative z-[70] flex h-[86px] items-center border-b border-[#1A2432] bg-[#0A0F16]/88 px-5 backdrop-blur-sm">
      <div className="flex w-full items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3">
          <div className="min-w-0">
            <h1 className="truncate text-lg font-semibold tracking-tight text-[#E8ECF4]">{page.title}</h1>
            <p className="truncate text-[12px] text-[#6D7A90]">{page.subtitle}</p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div className="hidden text-xs font-mono text-[#4A5568] xl:block">
            {time.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
          </div>

          <button
            onClick={refreshStatus}
            disabled={checking}
            className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4] disabled:cursor-not-allowed disabled:opacity-50"
            title={checking ? 'Refreshing...' : 'Refresh backend, assistant, and history'}
          >
            <RefreshCw size={15} className={checking ? 'animate-spin' : ''} />
          </button>

          <div className="relative" ref={notificationsRef}>
            <button
              onClick={toggleNotifications}
              className="relative flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
              title="Notifications"
              aria-expanded={notificationsOpen}
            >
              <Bell size={15} />
              {unreadCount > 0 ? (
                <span className="absolute -top-1 -right-1 min-w-[16px] rounded-full bg-[#FF4D4D] px-1 text-[9px] font-mono leading-4 text-white">
                  {Math.min(unreadCount, 9)}
                </span>
              ) : backendStatus.online ? (
                <span className="absolute right-1.5 top-1.5 h-1.5 w-1.5 rounded-full bg-[#06D6A0]" />
              ) : null}
            </button>

            {activeNotificationVisible && (
              <div className="pointer-events-none absolute right-0 top-full z-[145] mt-4 w-[360px] max-w-[min(360px,calc(100vw-40px))] animate-slide-up">
                <div className={`pointer-events-auto relative overflow-visible rounded-[24px] ${notificationTone.border}`}>
                  <div className={`absolute -top-2 right-5 h-4 w-4 rotate-45 rounded-[4px] border-l border-t ${notificationTone.arrow}`} />
                  <div className={`overflow-hidden rounded-[24px] rounded-tr-[10px] border shadow-[0_24px_70px_rgba(0,0,0,0.36)] backdrop-blur-xl ${notificationTone.border} ${notificationTone.panel}`}>
                    <div className={`flex items-start justify-between gap-3 border-b px-4 py-3 ${notificationTone.header}`}>
                      <div className="min-w-0 pr-2">
                        <div className={`text-[10px] font-mono uppercase tracking-[0.22em] ${notificationTone.eyebrow}`}>
                          {page.title}
                        </div>
                        <div className="mt-1 text-xs font-semibold text-[#E8ECF4]">{notificationTone.title}</div>
                      </div>
                      <button
                        onClick={dismissActiveNotification}
                        className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-[#1E2433] bg-[#0E141D] text-[#6D7A90] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
                        title="Dismiss notification"
                      >
                        <X size={12} />
                      </button>
                    </div>

                    <div className="flex items-start gap-3 px-4 py-3">
                      <div className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-2xl border ${notificationTone.iconWrap}`}>
                        {notification?.type === 'error' ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}
                      </div>
                      <div className="min-w-0">
                        <div className="text-[12px] leading-relaxed text-[#E8ECF4]">{notification?.msg}</div>
                        <div className="mt-2 flex items-center gap-2 text-[10px] font-mono text-[#6D7A90]">
                          <span>{notification?.timestamp ? new Date(notification.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : 'Just now'}</span>
                          <span>|</span>
                          <span>Bell keeps the full history</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {notificationsOpen && (
              <div className="absolute right-0 top-full z-[140] mt-4 w-[360px] max-w-[min(360px,calc(100vw-40px))] animate-slide-up">
                <div className="absolute -top-2 right-5 h-4 w-4 rotate-45 rounded-[4px] border-l border-t border-[#1E2433] bg-[#0F141D]" />
                <div className="overflow-hidden rounded-[24px] rounded-tr-[10px] border border-[#1E2433] bg-[#0F141D] shadow-2xl">
                  <div className="flex items-center justify-between border-b border-[#1E2433] bg-[#111824] px-4 py-3">
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-[#E8ECF4]">Notifications</div>
                      <div className="text-[10px] font-mono text-[#4A5568]">{notifications.length} recent events</div>
                    </div>
                    <button
                      onClick={clearNotificationHistory}
                      className="inline-flex items-center gap-1 text-[10px] font-mono text-[#4A5568] transition-colors hover:text-[#FF8080]"
                    >
                      <Trash2 size={11} /> Clear
                    </button>
                  </div>

                  <div className="max-h-[340px] overflow-y-auto">
                    {notifications.length === 0 ? (
                      <div className="px-4 py-6 text-center text-[11px] font-mono text-[#4A5568]">No notifications yet.</div>
                    ) : notifications.map((item) => (
                      <div key={item.id} className="border-b border-[#1E2433] px-4 py-3 last:border-0">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className={`text-[11px] leading-relaxed ${item.type === 'success' ? 'text-[#B7FFF5]' : 'text-[#FFB6B6]'}`}>
                              {item.msg}
                            </div>
                            <div className="mt-1 text-[10px] font-mono text-[#4A5568]">
                              {new Date(item.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                            </div>
                          </div>
                          <button
                            onClick={() => dismissNotificationItem(item.id)}
                            className="text-[10px] font-mono text-[#4A5568] transition-colors hover:text-[#E8ECF4]"
                          >
                            x
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => avatarInputRef.current?.click()}
            onDragEnter={(event) => {
              event.preventDefault()
              setAvatarDragActive(true)
            }}
            onDragOver={(event) => event.preventDefault()}
            onDragLeave={() => setAvatarDragActive(false)}
            onDrop={handleAvatarDrop}
            className={`relative flex h-11 w-11 items-center justify-center overflow-hidden rounded-2xl border bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#4F8CFF]/35 hover:text-[#B6D3FF] ${
              avatarDragActive ? 'border-[#00F5D4]/60 ring-2 ring-[#00F5D4]/20' : 'border-[#1E2433]'
            }`}
            title="Click to choose a profile picture, or drag and drop an image here. Sign-in comes later."
          >
            {avatarDataUrl ? (
              <img src={avatarDataUrl} alt="Profile" className="h-full w-full object-cover" />
            ) : (
              <UserCircle2 size={16} />
            )}
          </button>
          <input
            ref={avatarInputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={handleAvatarInputChange}
          />
        </div>
      </div>
    </header>
  )
}
