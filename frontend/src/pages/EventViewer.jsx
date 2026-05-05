import React, { useMemo, useState } from 'react'
import {
  AlertTriangle,
  Bell,
  CheckCircle,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { useApp } from '../utils/AppContext'

function eventTone(type) {
  return type === 'success'
    ? {
        icon: CheckCircle,
        badge: 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]',
        text: 'text-[#B7FFF5]',
      }
    : {
        icon: AlertTriangle,
        badge: 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FFB3B3]',
        text: 'text-[#FFB6B6]',
      }
}

function formatEventTime(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Unknown time'
  return date.toLocaleString([], {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export default function EventViewer() {
  const { eventLog, clearEventLog, dismissEventLogItem } = useApp()
  const [query, setQuery] = useState('')
  const filteredEvents = useMemo(() => {
    const normalized = query.trim().toLowerCase()
    if (!normalized) return eventLog
    return eventLog.filter((item) => String(item.msg || '').toLowerCase().includes(normalized))
  }, [eventLog, query])

  return (
    <div className="space-y-5 animate-fade-in max-w-5xl">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <div className="text-[10px] font-mono text-[#00F5D4]">// EVENT VIEWER</div>
          <div className="mt-1 text-xl font-display font-bold text-[#E8ECF4]">Priority event history</div>
          <div className="mt-1 text-sm text-[#8892A4]">
            Persistent automation, provider, repair, driver, and backend events from previous sessions.
          </div>
        </div>
        <button
          type="button"
          onClick={clearEventLog}
          disabled={eventLog.length === 0}
          className="inline-flex items-center gap-2 rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#8892A4] hover:border-[#FF4D4D]/35 hover:text-[#FF9B9B] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Trash2 size={12} />
          Clear Log
        </button>
      </div>

      <div className="card p-4">
        <div className="flex items-center gap-3 rounded-xl border border-[#1E2433] bg-[#0A0C10] px-3 py-2">
          <Search size={14} className="text-[#4A5568]" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search priority events..."
            className="min-w-0 flex-1 bg-transparent text-sm text-[#E8ECF4] outline-none placeholder:text-[#4A5568]"
          />
          <div className="text-[10px] font-mono text-[#4A5568]">{filteredEvents.length} / {eventLog.length}</div>
        </div>
      </div>

      <div className="card overflow-hidden">
        {filteredEvents.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-3 px-4 py-12 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-[#1E2433] bg-[#10141D] text-[#4A5568]">
              <Bell size={18} />
            </div>
            <div className="text-sm text-[#E8ECF4]">No priority events found.</div>
            <div className="max-w-md text-xs leading-relaxed text-[#6D7A90]">
              Routine UI messages like copy, edit, and remove actions stay out of this log.
            </div>
          </div>
        ) : filteredEvents.map((item) => {
          const tone = eventTone(item.type)
          const Icon = tone.icon
          return (
            <div key={item.id} className="border-b border-[#1E2433] px-4 py-4 last:border-0">
              <div className="flex items-start gap-3">
                <div className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border ${tone.badge}`}>
                  <Icon size={14} />
                </div>
                <div className="min-w-0 flex-1">
                  <div className={`text-sm leading-relaxed ${tone.text}`}>{item.msg}</div>
                  <div className="mt-1 text-[10px] font-mono text-[#4A5568]">{formatEventTime(item.timestamp)}</div>
                </div>
                <button
                  type="button"
                  onClick={() => dismissEventLogItem(item.id)}
                  className="flex h-7 w-7 items-center justify-center rounded-lg border border-transparent text-[#4A5568] hover:border-[#1E2433] hover:text-[#E8ECF4]"
                  title="Remove event"
                >
                  <X size={12} />
                </button>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
