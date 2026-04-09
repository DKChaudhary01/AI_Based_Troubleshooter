import React from 'react'
import { NavLink } from 'react-router-dom'
import {
  LayoutDashboard, Search, Wrench, Monitor, Clock, MessageSquare, Zap
} from 'lucide-react'

const NAV_ITEMS = [
  { to: '/dashboard', icon: LayoutDashboard, label: 'Dashboard', shortcut: '1' },
  { to: '/analyzer', icon: Search, label: 'Analyzer', shortcut: '2' },
  { to: '/autofix', icon: Wrench, label: 'Guided Fix', shortcut: '3' },
  { to: '/system', icon: Monitor, label: 'System', shortcut: '4' },
  { to: '/history', icon: Clock, label: 'History', shortcut: '5' },
]

export default function Sidebar({ onChatToggle, chatOpen }) {
  return (
    <aside className="flex flex-col w-[220px] min-w-[220px] h-full bg-[#0F1117] border-r border-[#1E2433] z-10">
      <div className="flex items-center gap-2 px-5 py-5 border-b border-[#1E2433]">
        <div className="w-8 h-8 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/30 flex items-center justify-center glow-cyan">
          <Zap size={16} className="text-[#00F5D4]" />
        </div>
        <div>
          <div className="text-sm font-bold font-mono text-[#E8ECF4] tracking-wider">CTRL + YOU</div>
          <div className="text-[10px] text-[#8892A4] font-mono">AI Desktop Troubleshooter</div>
        </div>
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        <div className="text-[10px] text-[#4A5568] font-mono tracking-widest px-2 mb-3">NAVIGATION</div>
        {NAV_ITEMS.map(({ to, icon: Icon, label, shortcut }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-body transition-all duration-150 group relative
               ${isActive
                 ? 'bg-[#00F5D4]/10 text-[#00F5D4] border border-[#00F5D4]/20'
                 : 'text-[#8892A4] hover:text-[#E8ECF4] hover:bg-[#161A24]'
               }`
            }
          >
            {({ isActive }) => (
              <>
                {isActive && (
                  <div className="absolute left-0 top-1/2 -translate-y-1/2 w-0.5 h-5 bg-[#00F5D4] rounded-full" />
                )}
                <Icon size={16} />
                <span className="flex-1">{label}</span>
                <span className={`text-[10px] font-mono px-1.5 py-0.5 rounded border transition-colors
                  ${isActive
                    ? 'border-[#00F5D4]/30 text-[#00F5D4]/60'
                    : 'border-[#1E2433] text-[#4A5568] group-hover:border-[#2A3244]'
                  }`}
                >
                  {shortcut}
                </span>
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="px-3 pb-4 border-t border-[#1E2433] pt-3">
        <button
          onClick={onChatToggle}
          className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all duration-150
            ${chatOpen
              ? 'bg-[#A855F7]/10 text-[#A855F7] border border-[#A855F7]/20'
              : 'text-[#8892A4] hover:text-[#E8ECF4] hover:bg-[#161A24]'
            }`}
        >
          <MessageSquare size={16} />
          <span>Ctrl + You Chat</span>
          {chatOpen && <div className="w-2 h-2 rounded-full bg-[#A855F7] animate-pulse ml-auto" />}
        </button>

        <div className="mt-3 px-3">
          <div className="text-[10px] text-[#4A5568] font-mono">v1.1.0 assistant prototype</div>
        </div>
      </div>
    </aside>
  )
}
