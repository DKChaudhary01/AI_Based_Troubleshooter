import React from 'react'
import { NavLink } from 'react-router-dom'
import {
  ChevronLeft,
  ChevronRight,
  Clock,
  Gauge,
  LayoutDashboard,
  MessageSquare,
  Monitor,
  Search,
  Settings2,
  Wrench,
  Zap,
} from 'lucide-react'

export const NAV_ITEMS = [
  { to: '/chat', icon: MessageSquare, label: 'Assistant', shortcut: '1' },
  { to: '/analyzer', icon: Search, label: 'Analyzer', shortcut: '2' },
  { to: '/autofix', icon: Wrench, label: 'Guided Fix', shortcut: '3' },
  { to: '/system', icon: Monitor, label: 'System', shortcut: '4' },
  { to: '/history', icon: Clock, label: 'History', shortcut: '5' },
  { to: '/dashboard', icon: LayoutDashboard, label: 'Dashboard', shortcut: '6' },
  { to: '/optimizer', icon: Gauge, label: 'Optimizer', shortcut: '7' },
]

export default function Sidebar({ collapsed, onToggleCollapse, onOpenSettings, shortcutBindings = {} }) {
  return (
    <aside className={`flex h-full flex-col border-r border-[#1A2432] bg-[linear-gradient(180deg,rgba(11,15,22,0.98),rgba(8,11,17,0.98))] transition-all duration-200 ${
      collapsed ? 'w-[82px] min-w-[82px]' : 'w-[248px] min-w-[248px]'
    }`}
    >
      <div className="flex items-center gap-3 border-b border-[#1E2433] px-4 py-4">
        <div className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#00F5D4]/20 bg-[#00F5D4]/10 shadow-[0_0_20px_rgba(0,245,212,0.08)]">
          <Zap size={18} className="text-[#00F5D4]" />
        </div>

        {!collapsed && (
          <div className="min-w-0 flex-1">
            <div className="text-sm font-bold tracking-[0.24em] text-[#E8ECF4]">CTRL + YOU</div>
            <div className="mt-1 text-[10px] font-mono text-[#6D7A90]">
              Chat-first desktop troubleshooting
            </div>
          </div>
        )}

        <button
          onClick={onToggleCollapse}
          className="flex h-9 w-9 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
          title={collapsed ? 'Expand navigation' : 'Collapse navigation'}
        >
          {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
        </button>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-4">
        {!collapsed && (
          <div className="px-2 pb-3 text-[10px] font-mono tracking-[0.24em] text-[#4A5568]">
            WORKSPACE
          </div>
        )}

        {NAV_ITEMS.map(({ to, icon: Icon, label, shortcut }) => (
          <NavLink
            key={to}
            to={to}
            title={label}
            className={({ isActive }) => `group relative flex items-center gap-3 rounded-2xl border px-3 py-3 text-sm transition-all ${
              isActive
                ? 'border-[#4F8CFF]/30 bg-[#122033] text-[#E8ECF4] shadow-[0_10px_30px_rgba(59,130,246,0.12)]'
                : 'border-transparent text-[#7F8BA0] hover:border-[#1E2433] hover:bg-[#10141D] hover:text-[#E8ECF4]'
            } ${collapsed ? 'justify-center px-0' : ''}`}
          >
            {({ isActive }) => (
              <>
                {isActive && <span className="absolute left-0 top-1/2 h-7 w-1 -translate-y-1/2 rounded-r-full bg-[#4F8CFF]" />}
                <Icon size={17} className={isActive ? 'text-[#8CB3FF]' : ''} />

                {!collapsed && (
                  <>
                    <span className="flex-1">{label}</span>
                    <span className={`rounded-lg border px-1.5 py-0.5 text-[10px] font-mono ${
                      isActive
                        ? 'border-[#4F8CFF]/20 text-[#8CB3FF]'
                        : 'border-[#1E2433] text-[#4A5568] group-hover:border-[#2A3244]'
                    }`}
                    >
                      Ctrl+{String(shortcutBindings[to] || shortcut).toUpperCase()}
                    </span>
                  </>
                )}
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-[#1E2433] px-3 py-4">
        {!collapsed ? (
          <button
            onClick={onOpenSettings}
            className="flex w-full items-center gap-3 rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3 text-left transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#00F5D4]">
              <Settings2 size={16} />
            </div>
            <div className="min-w-0">
              <div className="text-[10px] font-mono tracking-[0.22em] text-[#00F5D4]">// SETTINGS</div>
              <div className="mt-1 text-[12px] leading-relaxed text-[#8892A4]">
                Startup, default mode, and provider/account controls.
              </div>
            </div>
          </button>
        ) : (
          <button
            onClick={onOpenSettings}
            className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#00F5D4] transition-colors hover:border-[#2A3244]"
            title="Open settings"
          >
            <Settings2 size={16} />
          </button>
        )}
      </div>
    </aside>
  )
}
