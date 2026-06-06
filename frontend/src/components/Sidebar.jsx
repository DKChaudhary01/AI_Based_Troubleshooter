import React, { useMemo, useState } from 'react'
import { Reorder, useDragControls } from 'framer-motion'
import { NavLink } from 'react-router-dom'
import {
  ChevronLeft,
  ChevronRight,
  Clock,
  Gauge,
  Info,
  LayoutDashboard,
  MessageSquare,
  Monitor,
  Boxes,
  Search,
  Settings,
  Wrench,
} from 'lucide-react'

const NAV_ORDER_STORAGE_KEY = 'ctrl-you.nav-order.v1'

function DriverBoosterIcon({ size = 19, className = '' }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className={className} fill="none" aria-hidden="true">
      <path d="M12 3.5a8.5 8.5 0 1 0 8.15 6.1" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M13.7 2.8h6.4v6.4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M19.7 3.2 13.4 9.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M12 8.4a3.6 3.6 0 1 0 3.6 3.6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M12 12h.01" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  )
}

function LogsIcon({ size = 19, className = '' }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className={className} fill="none" aria-hidden="true">
      <path d="M7 3.5h7.4L19 8.1v12.4H7a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2Z" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
      <path d="M14 3.8V8h4.4" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
      <path d="M8 11.5h8M8 14.5h8M8 17.5h5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  )
}

function NeonBoltIcon() {
  return (
    <svg className="cy-logo-bolt" width="30" height="30" viewBox="0 0 32 32" fill="none" aria-hidden="true">
      <defs>
        <filter id="cyBoltGlow" x="-80%" y="-80%" width="260%" height="260%">
          <feGaussianBlur stdDeviation="1.25" result="blur" />
          <feColorMatrix
            in="blur"
            type="matrix"
            values="0 0 0 0 0
                    0 0 0 0 0.96
                    0 0 0 0 0.83
                    0 0 0 0.85 0"
          />
          <feMerge>
            <feMergeNode />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>
      <path className="cy-logo-bolt__echo" d="M18.7 3.4 8.8 17.1h7.2l-2.3 11.5 9.8-14.8h-7.1l2.3-10.4Z" />
      <path className="cy-logo-bolt__top" d="M18.7 3.4 8.8 17.1h7.2l1.05-5.14 1.65-8.56Z" />
      <path className="cy-logo-bolt__bottom" d="m16 17.1-2.3 11.5 9.8-14.8h-7.1L16 17.1Z" />
      <g className="cy-logo-bolt__sparks">
        <path d="M22.8 7.2h3.1" />
        <path d="M6.4 22.1H9" />
        <path d="M23.2 22.7 25 24.4" />
        <path d="M8.2 7.4 6.6 5.7" />
      </g>
    </svg>
  )
}

export const NAV_ITEMS = [
  { to: '/dashboard', icon: LayoutDashboard, label: 'Dashboard', shortcut: '1', description: 'System overview, health signals, live usage, and quick entry points.' },
  { to: '/chat', icon: MessageSquare, label: 'Assistant', shortcut: '2', description: 'Normal chatbot flow plus desktop commands, fixes, media, and follow-up help.' },
  { to: '/analyzer', icon: Search, label: 'Analyzer', shortcut: '3', description: 'Analyze pasted text, screenshots, and Ctrl+U captures into a diagnosis.' },
  { to: '/autofix', icon: Wrench, label: 'Guided Fix', shortcut: '4', description: 'Apply selected fixes step by step with snapshots, actions, and verification.' },
  { to: '/driver-booster', icon: DriverBoosterIcon, label: 'Driver Booster', shortcut: '5', description: 'Scan hardware IDs, drivers, runtimes, and official update options.' },
  { to: '/optimizer', icon: Gauge, label: 'Optimizer', shortcut: '6', description: 'Free disk space, reduce background load, and run AI deep-clean planning.' },
  { to: '/event-viewer', icon: LogsIcon, label: 'Logs', shortcut: '7', description: 'Priority app events and persistent notification history across sessions.' },
  { to: '/system', icon: Monitor, label: 'System', shortcut: '8', description: 'Machine, environment, hardware, and live operating-system details.' },
  { to: '/toolkit', icon: Boxes, label: 'Toolkit', shortcut: '9', description: 'Runtimes, SDK-style dependencies, package versions, and install/update controls.' },
  { to: '/history', icon: Clock, label: 'History', shortcut: '0', description: 'Past analyses, feedback, fixes, and assistant memory.' },
]

const NAV_ITEM_MOTION = {
  type: 'spring',
  stiffness: 520,
  damping: 34,
  mass: 0.74,
}
const NAV_SLOT_HEIGHT = 50

function readNavOrder() {
  if (typeof window === 'undefined') return NAV_ITEMS.map((item) => item.to)
  try {
    const parsed = JSON.parse(window.localStorage.getItem(NAV_ORDER_STORAGE_KEY) || '[]')
    return Array.isArray(parsed) ? parsed : NAV_ITEMS.map((item) => item.to)
  } catch {
    return NAV_ITEMS.map((item) => item.to)
  }
}

function SidebarNavItem({
  item,
  collapsed,
  shortcutBindings,
  draggingRoute,
  setDraggingRoute,
  itemIndex,
}) {
  const { to, icon: Icon, label, shortcut, description } = item
  const dragControls = useDragControls()
  const infoPlacementClass = itemIndex < 2
    ? 'top-0 translate-y-0'
    : 'top-1/2 -translate-y-1/2'

  return (
    <Reorder.Item
      as="div"
      value={to}
      dragListener={false}
      dragControls={dragControls}
      dragElastic={0.08}
      transition={NAV_ITEM_MOTION}
      whileDrag={{
        scale: 1.035,
        zIndex: 90,
        boxShadow: '0 22px 60px rgba(0, 245, 212, 0.16)',
      }}
      onDragStart={() => setDraggingRoute(to)}
      onDragEnd={() => setDraggingRoute('')}
      className={`relative h-[50px] ${draggingRoute === to ? 'z-[90]' : ''}`}
    >
      <NavLink
        to={to}
        title={collapsed ? label : undefined}
        draggable={false}
        className={({ isActive }) => `group relative flex h-full max-w-full select-none items-center rounded-xl border text-sm transition-[background-color,border-color,box-shadow,opacity,transform,color] duration-150 ease-out ${
          isActive
            ? 'border-[#4F8CFF]/30 bg-[#122033] text-[#E8ECF4] shadow-[0_10px_30px_rgba(59,130,246,0.12)]'
            : 'border-transparent text-[#7F8BA0] hover:border-[#1E2433] hover:bg-[#10141D] hover:text-[#E8ECF4]'
        } ${draggingRoute === to ? 'opacity-95' : ''} ${collapsed ? 'mx-auto w-[52px] justify-center px-0' : 'w-full cursor-default pl-[56px] pr-3'}`}
      >
        {({ isActive }) => (
          <>
            {collapsed && isActive && <span className="absolute left-0 top-1/2 h-6 w-1 -translate-y-1/2 rounded-r-full bg-[#4F8CFF]" />}

            {!collapsed && (
              <span
                role="button"
                tabIndex={-1}
                aria-label={`Drag ${label}`}
                onPointerDown={(event) => {
                  event.preventDefault()
                  event.stopPropagation()
                  dragControls.start(event)
                }}
                className={`absolute left-0 top-1/2 flex h-7 w-3.5 -translate-y-1/2 cursor-grab items-center justify-center rounded-r-full transition-[background-color,opacity,box-shadow,transform] duration-150 active:cursor-grabbing ${
                  isActive
                    ? 'bg-[#4F8CFF]/95 opacity-100 shadow-[0_0_18px_rgba(79,140,255,0.35)]'
                    : 'bg-[#4F8CFF]/25 opacity-0 group-hover:opacity-100 group-hover:bg-[#4F8CFF]/78 group-hover:shadow-[0_0_18px_rgba(79,140,255,0.24)]'
                }`}
              >
                <span className="flex flex-col items-center justify-center gap-0.5 transition-all duration-150 group-hover:gap-[2px]">
                  {[0, 1, 2].map((dot) => (
                    <span
                      key={dot}
                      className={`h-1 w-1 rounded-full bg-white/70 transition-[width,height,border-radius,opacity] duration-150 group-hover:h-0.5 group-hover:w-2.5 group-hover:rounded-full group-hover:opacity-100 ${
                        isActive ? 'opacity-60' : 'opacity-0'
                      }`}
                    />
                  ))}
                </span>
              </span>
            )}

            <span className={`flex h-6 w-6 shrink-0 items-center justify-center ${collapsed ? '' : 'absolute left-[23px] top-1/2 -translate-y-1/2'}`}>
              <Icon size={19} className={isActive ? 'text-[#8CB3FF]' : ''} />
            </span>

            {!collapsed && (
              <>
                <span className="min-w-0 flex-1 truncate pr-8">{label}</span>
                <span
                  role="button"
                  tabIndex={-1}
                  aria-label={`${label} info`}
                  onPointerDown={(event) => {
                    event.preventDefault()
                    event.stopPropagation()
                  }}
                  onClick={(event) => {
                    event.preventDefault()
                    event.stopPropagation()
                  }}
                  className={`peer/info absolute right-3 top-1/2 flex h-6 w-6 -translate-y-1/2 items-center justify-center rounded-full border text-[11px] opacity-0 transition-[opacity,border-color,background-color,color,box-shadow,transform] duration-150 group-hover:opacity-100 hover:scale-105 ${
                    isActive
                      ? 'border-[#4F8CFF]/35 bg-[#4F8CFF]/10 text-[#A9C7FF] hover:shadow-[0_0_18px_rgba(79,140,255,0.28)]'
                      : 'border-[#1E2433] bg-[#0D121B] text-[#6D7A90] hover:border-[#00F5D4]/35 hover:text-[#00F5D4] hover:shadow-[0_0_18px_rgba(0,245,212,0.18)]'
                  }`}
                >
                  <Info size={13} />
                </span>
                <span className={`pointer-events-none absolute right-10 z-[120] hidden w-[188px] rounded-2xl border border-[#1E2433] bg-[#0C111A]/98 p-3 text-left shadow-[0_18px_50px_rgba(0,0,0,0.35)] backdrop-blur-xl peer-hover/info:block ${infoPlacementClass}`}>
                  <span className="block text-[10px] font-mono tracking-[0.12em] text-[#00F5D4]">
                    {label} (Ctrl+{String(shortcutBindings[to] || shortcut).toUpperCase()})
                  </span>
                  <span className="mt-1.5 block text-[11px] leading-relaxed text-[#AAB6C8]">
                    {description}
                  </span>
                </span>
              </>
            )}
          </>
        )}
      </NavLink>
    </Reorder.Item>
  )
}

export default function Sidebar({ collapsed, onToggleCollapse, onOpenSettings, shortcutBindings = {} }) {
  const [navOrder, setNavOrder] = useState(() => readNavOrder())
  const [draggingRoute, setDraggingRoute] = useState('')
  const orderedItems = useMemo(() => {
    const itemMap = new Map(NAV_ITEMS.map((item) => [item.to, item]))
    const ordered = navOrder.map((route) => itemMap.get(route)).filter(Boolean)
    const missing = NAV_ITEMS.filter((item) => !navOrder.includes(item.to))
    return [...ordered, ...missing]
  }, [navOrder])

  function persistOrder(nextOrder) {
    setNavOrder(nextOrder)
    try {
      window.localStorage.setItem(NAV_ORDER_STORAGE_KEY, JSON.stringify(nextOrder))
    } catch {
      // Keep drag reorder usable even if localStorage is unavailable.
    }
  }

  return (
    <aside className={`relative z-[80] flex h-full flex-col overflow-x-visible border-r border-[#1A2432] bg-[linear-gradient(180deg,rgba(11,15,22,0.98),rgba(8,11,17,0.98))] transition-[width,min-width] duration-150 ease-[cubic-bezier(0.22,0.9,0.24,1)] ${
      collapsed ? 'w-[90px] min-w-[90px]' : 'w-[248px] min-w-[248px]'
    }`}
    >
      <div className={`relative flex h-[86px] items-center border-b border-[#1E2433] px-4 ${
        collapsed ? 'justify-center' : 'gap-3'
      }`}>
        <div className="cy-logo-orb flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-[#00F5D4]/20 bg-[#00F5D4]/10 shadow-[0_0_20px_rgba(0,245,212,0.08)]">
          <NeonBoltIcon />
        </div>

        {!collapsed && (
          <div className="min-w-0 flex-1 pr-9 transition-opacity duration-100">
            <div className="whitespace-nowrap text-[13px] font-bold tracking-[0.22em] text-[#E8ECF4]">CTRL + YOU</div>
            <div className="mt-1 text-[10px] font-mono text-[#6D7A90]">
              Chat-first desktop troubleshooting
            </div>
          </div>
        )}

        {!collapsed && (
          <button
            onClick={onToggleCollapse}
            className="group absolute right-3 top-1/2 flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-full border border-white/[0.08] bg-white/[0.045] text-[#AAB6C8]/80 shadow-[0_10px_26px_rgba(0,0,0,0.2),inset_0_1px_0_rgba(255,255,255,0.08)] backdrop-blur-xl transition-[border-color,color,background-color,transform,box-shadow] duration-150 ease-out hover:-translate-y-[calc(50%+1px)] hover:border-white/[0.16] hover:bg-white/[0.085] hover:text-[#F3F7FF] hover:shadow-[0_14px_30px_rgba(0,0,0,0.26),inset_0_1px_0_rgba(255,255,255,0.14)]"
            title="Collapse navigation"
          >
            <ChevronLeft size={13} className="transition-transform duration-150 group-hover:-translate-x-0.5" />
          </button>
        )}
      </div>

      {collapsed && (
        <button
          onClick={onToggleCollapse}
          className="group absolute right-[-10px] top-[27px] z-20 flex h-8 w-6 items-center justify-center rounded-full border border-white/[0.1] bg-[#111827]/45 text-[#B9C4D8]/80 shadow-[0_14px_34px_rgba(0,0,0,0.28),inset_0_1px_0_rgba(255,255,255,0.1)] backdrop-blur-xl transition-[border-color,color,background-color,transform,box-shadow] duration-150 ease-out hover:translate-x-0.5 hover:border-white/[0.2] hover:bg-[#1B2535]/65 hover:text-[#F3F7FF] hover:shadow-[0_18px_38px_rgba(0,0,0,0.34),inset_0_1px_0_rgba(255,255,255,0.16)]"
          title="Expand navigation"
        >
          <ChevronRight size={13} className="transition-transform duration-150 group-hover:translate-x-0.5" />
        </button>
      )}

      <nav className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-3 py-3">
        <Reorder.Group
          as="div"
          axis="y"
          values={orderedItems.map((item) => item.to)}
          onReorder={(nextOrder) => {
            if (!collapsed) persistOrder(nextOrder)
          }}
          style={{ gridAutoRows: `${NAV_SLOT_HEIGHT}px` }}
          className="grid gap-1"
        >
          {orderedItems.map((item, index) => (
            <SidebarNavItem
              key={item.to}
              item={item}
              itemIndex={index}
              collapsed={collapsed}
              shortcutBindings={shortcutBindings}
              draggingRoute={draggingRoute}
              setDraggingRoute={setDraggingRoute}
            />
          ))}
        </Reorder.Group>
      </nav>

      <div className="flex h-[92px] shrink-0 items-center border-t border-[#1E2433] px-3">
        {!collapsed ? (
          <button
            onClick={onOpenSettings}
            className="flex h-11 w-full items-center justify-center gap-2 rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 text-center transition-[border-color,box-shadow,background-color,color] duration-150 hover:border-[#00F5D4]/45 hover:bg-[#00F5D4]/[0.035] hover:text-[#E8ECF4] hover:shadow-[0_0_22px_rgba(0,245,212,0.16),inset_0_0_18px_rgba(0,245,212,0.045)]"
          >
            <Settings size={15} className="text-[#00F5D4]" />
            <span className="text-[10px] font-mono tracking-[0.22em] text-[#00F5D4]">SETTINGS</span>
          </button>
        ) : (
          <button
            onClick={onOpenSettings}
            className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#00F5D4] transition-colors hover:border-[#2A3244]"
            title="Open settings"
          >
            <Settings size={17} />
          </button>
        )}
      </div>
    </aside>
  )
}
