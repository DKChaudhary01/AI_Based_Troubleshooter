import React, { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Bell, Wifi, WifiOff, RefreshCw, Sparkles } from 'lucide-react'
import { useApp } from '../utils/AppContext'

const PAGE_TITLES = {
  '/dashboard': { title: 'Dashboard', subtitle: 'System overview and assistant health' },
  '/analyzer': { title: 'Issue Analyzer', subtitle: 'Diagnose Windows, install, and configuration problems' },
  '/autofix': { title: 'Guided Fix Plan', subtitle: 'Review the safest remediation sequence' },
  '/system': { title: 'System Information', subtitle: 'Environment, runtime, and machine details' },
  '/history': { title: 'Troubleshooting History', subtitle: 'Previously analyzed issues and runs' },
}

export default function TopBar() {
  const location = useLocation()
  const page = PAGE_TITLES[location.pathname] || { title: 'CTRL+YOU', subtitle: '' }
  const [time, setTime] = useState(new Date())
  const [checking, setChecking] = useState(false)
  const { backendStatus, checkBackend, assistantStatus, checkAssistant } = useApp()

  useEffect(() => {
    const id = window.setInterval(() => setTime(new Date()), 1000)
    return () => window.clearInterval(id)
  }, [])

  async function refreshStatus() {
    setChecking(true)
    await Promise.allSettled([checkBackend(), checkAssistant()])
    setChecking(false)
  }

  return (
    <header className="flex items-center justify-between px-6 py-3 border-b border-[#1E2433] bg-[#0F1117]/80 backdrop-blur-sm">
      <div>
        <h1 className="text-base font-semibold font-display text-[#E8ECF4] tracking-tight">{page.title}</h1>
        <p className="text-xs text-[#8892A4] font-mono">{page.subtitle}</p>
      </div>

      <div className="flex items-center gap-4">
        <div className="text-xs font-mono text-[#4A5568] hidden md:block">
          {time.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
        </div>

        <div className={`flex items-center gap-1.5 text-xs font-mono px-2.5 py-1 rounded border transition-colors ${assistantStatus.available
          ? 'text-[#00F5D4] border-[#00F5D4]/20 bg-[#00F5D4]/5'
          : 'text-[#FFD166] border-[#FFD166]/20 bg-[#FFD166]/5'
          }`}
        >
          <Sparkles size={11} />
          {assistantStatus.available ? assistantStatus.model : 'Local assistant'}
        </div>

        <button
          onClick={refreshStatus}
          className={`flex items-center gap-1.5 text-xs font-mono px-2.5 py-1 rounded border transition-colors
            ${backendStatus.online
              ? 'text-[#06D6A0] border-[#06D6A0]/20 bg-[#06D6A0]/5'
              : 'text-[#FF4D4D] border-[#FF4D4D]/20 bg-[#FF4D4D]/5'
            }`}
        >
          {backendStatus.online ? <Wifi size={11} /> : <WifiOff size={11} />}
          {backendStatus.online ? 'API Online' : 'API Offline'}
          <div className={`w-1.5 h-1.5 rounded-full ml-1 ${backendStatus.online ? 'bg-[#06D6A0] animate-pulse' : 'bg-[#FF4D4D]'}`} />
        </button>

        <button
          onClick={refreshStatus}
          className="w-7 h-7 rounded-lg border border-[#1E2433] flex items-center justify-center text-[#4A5568] hover:text-[#E8ECF4] hover:border-[#2A3244] transition-colors"
          title="Refresh backend status"
        >
          <RefreshCw size={13} className={checking ? 'animate-spin' : ''} />
        </button>

        <button className="relative w-7 h-7 rounded-lg border border-[#1E2433] flex items-center justify-center text-[#4A5568] hover:text-[#E8ECF4] hover:border-[#2A3244] transition-colors">
          <Bell size={13} />
          {backendStatus.online && <span className="absolute top-0.5 right-0.5 w-1.5 h-1.5 rounded-full bg-[#06D6A0]" />}
        </button>
      </div>
    </header>
  )
}
