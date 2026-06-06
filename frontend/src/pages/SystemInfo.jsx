import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  CheckCircle,
  Cpu,
  Globe,
  HardDrive,
  Loader2,
  Monitor,
  RefreshCw,
} from 'lucide-react'
import { getSystemInfoSection } from '../utils/api'
import { useApp } from '../utils/AppContext'

const SECTION_CONFIG = {
  os: { path: 'os', type: 'object', label: 'OS' },
  memory: { path: 'memory', type: 'object', label: 'Memory' },
  env: { path: 'env', type: 'items', label: 'Environment' },
  cpu: { path: 'cpu', type: 'object', label: 'CPU' },
}

const SECTION_KEYS = Object.keys(SECTION_CONFIG)
const INITIAL_DATA = {
  os: null,
  cpu: null,
  memory: null,
  env: [],
}
const INITIAL_LOADING = {
  os: false,
  cpu: false,
  memory: false,
  env: false,
}
const INITIAL_ERRORS = {
  os: '',
  cpu: '',
  memory: '',
  env: '',
}
const INITIAL_LOADED = {
  os: false,
  cpu: false,
  memory: false,
  env: false,
}

function InfoRow({ label, value, mono = true }) {
  return (
    <div className="flex items-center justify-between gap-4 py-2 border-b border-[#1E2433] last:border-0">
      <span className="text-xs text-[#8892A4]">{label}</span>
      <span className={`text-xs text-[#E8ECF4] text-right break-all ${mono ? 'font-mono' : ''}`}>{value}</span>
    </div>
  )
}

function InfoRowSkeleton() {
  return (
    <div className="flex items-center justify-between gap-4 py-2 border-b border-[#1E2433] last:border-0 animate-pulse">
      <div className="h-3 w-20 rounded bg-[#121826]" />
      <div className="h-3 w-28 rounded bg-[#121826]" />
    </div>
  )
}

function SectionStatusPill({ label, loading, ready, error }) {
  return (
    <div className={`inline-flex items-center gap-2 px-2.5 py-1 rounded-full border text-[10px] font-mono ${
      error
        ? 'border-[#FF4D4D]/30 text-[#FF7B7B] bg-[#FF4D4D]/8'
        : ready
          ? 'border-[#06D6A0]/25 text-[#7BE3C2] bg-[#06D6A0]/8'
          : 'border-[#1E2433] text-[#4A5568] bg-[#0C1017]'
    }`}
    >
      {loading ? <Loader2 size={10} className="animate-spin" /> : ready ? <CheckCircle size={10} /> : <span className="h-2 w-2 rounded-full bg-current opacity-60" />}
      <span>{label}</span>
    </div>
  )
}

export default function SystemInfo() {
  const { refreshTick } = useApp()
  const [sections, setSections] = useState(INITIAL_DATA)
  const [loading, setLoading] = useState(INITIAL_LOADING)
  const [errors, setErrors] = useState(INITIAL_ERRORS)
  const [loaded, setLoaded] = useState(INITIAL_LOADED)
  const [pageLoading, setPageLoading] = useState(false)
  const requestRef = useRef(0)

  const hasAnyData = useMemo(() => (
    Boolean(sections.os || sections.cpu || sections.memory)
    || sections.env.length > 0
  ), [sections])

  const loadSection = useCallback(async (sectionKey, requestId) => {
    const config = SECTION_CONFIG[sectionKey]
    if (!config) return null

    setLoading((prev) => ({ ...prev, [sectionKey]: true }))
    try {
      const payload = await getSystemInfoSection(config.path)
      if (requestRef.current !== requestId) return null

      const value = config.type === 'items' ? (payload.items || []) : payload
      setSections((prev) => ({ ...prev, [sectionKey]: value }))
      setErrors((prev) => ({ ...prev, [sectionKey]: '' }))
      setLoaded((prev) => ({ ...prev, [sectionKey]: true }))
      return value
    } catch (error) {
      if (requestRef.current !== requestId) return null
      setErrors((prev) => ({ ...prev, [sectionKey]: error.message || `Unable to load ${config.label.toLowerCase()}` }))
      setLoaded((prev) => ({ ...prev, [sectionKey]: true }))
      return null
    } finally {
      if (requestRef.current === requestId) {
        setLoading((prev) => ({ ...prev, [sectionKey]: false }))
      }
    }
  }, [])

  const refresh = useCallback(async () => {
    const requestId = Date.now()
    requestRef.current = requestId
    setPageLoading(true)
    setLoaded(INITIAL_LOADED)

    const tasks = SECTION_KEYS.map((sectionKey) => loadSection(sectionKey, requestId))
    await Promise.allSettled(tasks)

    if (requestRef.current === requestId) {
      setPageLoading(false)
    }
  }, [loadSection])

  useEffect(() => {
    void refresh()
  }, [refresh, refreshTick])

  return (
    <div className="w-full space-y-5 animate-fade-in">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <div className="text-[10px] font-mono text-[#00F5D4]">SYSTEM INFORMATION</div>
          <div className="mt-1 text-xs text-[#6D7A90]">Environment, hardware, and machine details.</div>
        </div>
        <button
          onClick={refresh}
          className="flex items-center gap-1.5 text-[10px] font-mono text-[#4A5568] hover:text-[#8892A4] transition-colors"
        >
          <RefreshCw size={11} className={pageLoading ? 'animate-spin' : ''} />
          Refresh
        </button>
      </div>

      <div className="flex flex-wrap gap-2">
        {SECTION_KEYS.map((sectionKey) => (
          <SectionStatusPill
            key={sectionKey}
            label={SECTION_CONFIG[sectionKey].label}
            loading={loading[sectionKey]}
            ready={Boolean(loaded[sectionKey] && !errors[sectionKey] && !loading[sectionKey])}
            error={errors[sectionKey]}
          />
        ))}
      </div>

      {!hasAnyData && pageLoading && (
        <div className="card px-4 py-3 text-xs font-mono text-[#4A5568]">
          Loading system information in stages. Faster sections will appear first while deeper checks continue in the background.
        </div>
      )}

      {SECTION_KEYS.some((sectionKey) => errors[sectionKey]) && (
        <div className="card px-4 py-3 text-xs font-mono text-[#FFB86B] border-[#FFB86B]/20">
          Some sections are still loading slowly or failed once. The page keeps every section that already completed successfully.
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="card p-4 min-h-[196px]">
          <div className="flex items-center gap-2 mb-3">
            <Monitor size={13} className="text-[#3B82F6]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Operating System</span>
            {loading.os && <Loader2 size={11} className="text-[#4A5568] animate-spin ml-auto" />}
          </div>
          {sections.os ? (
            <>
              <InfoRow label="OS" value={sections.os.name} />
              <InfoRow label="Kernel" value={sections.os.kernel} />
              <InfoRow label="Arch" value={sections.os.arch} />
              <InfoRow label="Uptime" value={sections.os.uptime} />
            </>
          ) : errors.os ? (
            <div className="text-xs font-mono text-[#FF4D4D]">{errors.os}</div>
          ) : (
            <>
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
            </>
          )}
        </div>

        <div className="card p-4 min-h-[196px]">
          <div className="flex items-center gap-2 mb-3">
            <Cpu size={13} className="text-[#A855F7]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Processor</span>
            {loading.cpu && <Loader2 size={11} className="text-[#4A5568] animate-spin ml-auto" />}
          </div>
          {sections.cpu ? (
            <>
              <InfoRow label="Model" value={sections.cpu.model} mono={false} />
              <InfoRow label="Cores" value={`${sections.cpu.cores} cores / ${sections.cpu.threads} threads`} />
              <InfoRow label="Freq" value={sections.cpu.freq} />
              <InfoRow label="Usage" value={`${sections.cpu.usage_percent || 0}%`} />
            </>
          ) : errors.cpu ? (
            <div className="text-xs font-mono text-[#FF4D4D]">{errors.cpu}</div>
          ) : (
            <>
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
            </>
          )}
        </div>

        <div className="card p-4 min-h-[196px]">
          <div className="flex items-center gap-2 mb-3">
            <HardDrive size={13} className="text-[#FFD166]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Memory</span>
            {loading.memory && <Loader2 size={11} className="text-[#4A5568] animate-spin ml-auto" />}
          </div>
          {sections.memory ? (
            <>
              <InfoRow label="Total" value={sections.memory.total} />
              <InfoRow label="Used" value={sections.memory.used} />
              <InfoRow label="Free" value={sections.memory.free} />
              <div className="mt-3 h-1.5 bg-[#1E2433] rounded-full overflow-hidden">
                <div
                  className="h-full rounded-full bg-[#FFD166] transition-all duration-700"
                  style={{ width: `${sections.memory.percent}%`, boxShadow: '0 0 8px rgba(255,209,102,0.5)' }}
                />
              </div>
              <div className="text-[10px] text-[#4A5568] font-mono mt-1 text-right">{sections.memory.percent}% used</div>
            </>
          ) : errors.memory ? (
            <div className="text-xs font-mono text-[#FF4D4D]">{errors.memory}</div>
          ) : (
            <>
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <div className="mt-3 h-1.5 rounded-full bg-[#121826] animate-pulse" />
              <div className="mt-2 ml-auto h-3 w-14 rounded bg-[#121826] animate-pulse" />
            </>
          )}
        </div>

        <div className="card p-4 min-h-[196px]">
          <div className="flex items-center gap-2 mb-3">
            <Globe size={13} className="text-[#06D6A0]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Environment</span>
            {loading.env && <Loader2 size={11} className="text-[#4A5568] animate-spin ml-auto" />}
          </div>
          {sections.env.length > 0 ? (
            sections.env.map(({ key, value }) => (
              <InfoRow key={key} label={key} value={value} />
            ))
          ) : errors.env ? (
            <div className="text-xs font-mono text-[#FF4D4D]">{errors.env}</div>
          ) : (
            <>
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
            </>
          )}
        </div>
      </div>
    </div>
  )
}
