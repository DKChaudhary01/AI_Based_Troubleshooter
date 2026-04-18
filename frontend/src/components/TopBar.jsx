import React, { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import {
  Bell,
  RefreshCw,
  Trash2,
} from 'lucide-react'
import { useApp } from '../utils/AppContext'

const PAGE_TITLES = {
  '/chat': { title: 'Assistant', subtitle: 'Talk to the app like a chatbot, then branch into fixes only when needed.' },
  '/dashboard': { title: 'Dashboard', subtitle: 'System overview and assistant health' },
  '/analyzer': { title: 'Issue Analyzer', subtitle: 'Parse text or screenshots into a guided diagnosis' },
  '/autofix': { title: 'Guided Fix Plan', subtitle: 'Review the safest remediation sequence' },
  '/system': { title: 'System Information', subtitle: 'Environment, runtime, and machine details' },
  '/history': { title: 'History', subtitle: 'Previous diagnoses, fixes, and assistant memory' },
}

export default function TopBar() {
  const location = useLocation()
  const page = PAGE_TITLES[location.pathname] || { title: 'CTRL+YOU', subtitle: '' }
  const [time, setTime] = useState(new Date())
  const [checking, setChecking] = useState(false)
  const {
    backendStatus,
    clearNotificationHistory,
    closeNotifications,
    dismissNotificationItem,
    notifications,
    notificationsOpen,
    refreshEverything,
    toggleNotifications,
  } = useApp()
  const notificationsRef = useRef(null)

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

  const unreadCount = notifications.filter((item) => !item.read).length

  return (
    <header className="relative z-[70] border-b border-[#1A2432] bg-[#0A0F16]/88 px-5 py-4 backdrop-blur-sm">
      <div className="flex items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3">
          <div className="min-w-0">
            <div className="text-[10px] font-mono tracking-[0.22em] text-[#4F8CFF]">
              {location.pathname === '/chat' ? '// CHAT WORKSPACE' : '// CTRL + YOU'}
            </div>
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
            className="flex h-10 w-10 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4] disabled:cursor-not-allowed disabled:opacity-50"
            title={checking ? 'Refreshing...' : 'Refresh backend, assistant, and history'}
          >
            <RefreshCw size={14} className={checking ? 'animate-spin' : ''} />
          </button>

          <div className="relative" ref={notificationsRef}>
            <button
              onClick={toggleNotifications}
              className="relative flex h-10 w-10 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
              title="Notifications"
              aria-expanded={notificationsOpen}
            >
              <Bell size={14} />
              {unreadCount > 0 ? (
                <span className="absolute -top-1 -right-1 min-w-[16px] rounded-full bg-[#FF4D4D] px-1 text-[9px] font-mono leading-4 text-white">
                  {Math.min(unreadCount, 9)}
                </span>
              ) : backendStatus.online ? (
                <span className="absolute right-1 top-1 h-1.5 w-1.5 rounded-full bg-[#06D6A0]" />
              ) : null}
            </button>

            {notificationsOpen && (
              <div className="absolute right-0 top-full z-[140] mt-2 w-[340px] overflow-hidden rounded-[22px] border border-[#1E2433] bg-[#0F141D] shadow-2xl animate-slide-up">
                <div className="flex items-center justify-between border-b border-[#1E2433] px-4 py-3">
                  <div>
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

                <div className="max-h-[320px] overflow-y-auto">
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
            )}
          </div>

        </div>
      </div>
    </header>
  )
}
