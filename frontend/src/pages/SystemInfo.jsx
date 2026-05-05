import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ChevronsUp,
  CheckCircle,
  Cpu,
  Download,
  ExternalLink,
  Globe,
  HardDrive,
  Loader2,
  Monitor,
  Package,
  RefreshCw,
  X,
  XCircle,
} from 'lucide-react'
import { getRuntimeVersionOptions, getSystemInfoSection, runAssistantAction } from '../utils/api'
import { useApp } from '../utils/AppContext'

const SECTION_CONFIG = {
  os: { path: 'os', type: 'object', label: 'OS' },
  memory: { path: 'memory', type: 'object', label: 'Memory' },
  env: { path: 'env', type: 'items', label: 'Environment' },
  packages: { path: 'npm-packages', type: 'items', label: 'Packages' },
  cpu: { path: 'cpu', type: 'object', label: 'CPU' },
  runtime: { path: 'runtime', type: 'items', label: 'Runtimes' },
}

const SECTION_KEYS = Object.keys(SECTION_CONFIG)
const INITIAL_DATA = {
  os: null,
  cpu: null,
  memory: null,
  env: [],
  runtime: [],
  packages: [],
}
const INITIAL_LOADING = {
  os: false,
  cpu: false,
  memory: false,
  env: false,
  runtime: false,
  packages: false,
}
const INITIAL_ERRORS = {
  os: '',
  cpu: '',
  memory: '',
  env: '',
  runtime: '',
  packages: '',
}
const INITIAL_LOADED = {
  os: false,
  cpu: false,
  memory: false,
  env: false,
  runtime: false,
  packages: false,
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

function RuntimeTileSkeleton() {
  return (
    <div className="flex items-center gap-3 px-4 py-3 border-r border-b border-[#1E2433] animate-pulse">
      <div className="h-3 w-3 rounded-full bg-[#121826] flex-shrink-0" />
      <div className="min-w-0 flex-1 space-y-2">
        <div className="h-3 w-20 rounded bg-[#121826]" />
        <div className="h-2.5 w-24 rounded bg-[#121826]" />
      </div>
      <div className="h-7 w-7 rounded border border-[#1E2433] bg-[#0C1017]" />
    </div>
  )
}

function PackageRowSkeleton() {
  return (
    <div className="flex items-center justify-between px-4 py-2.5 border-b border-[#1E2433] animate-pulse">
      <div className="h-3 w-28 rounded bg-[#121826]" />
      <div className="h-3 w-14 rounded bg-[#121826]" />
    </div>
  )
}

function snakeToCamel(value) {
  return String(value || '').replace(/_([a-z])/g, (_, char) => char.toUpperCase())
}

function buildRuntimeDraft(runtime, options = {}, existing = {}) {
  const defaults = options.install_options?.defaults || {}
  const versionItems = options.version_items || []
  const currentOption = versionItems.find((item) => item.is_current)
  const firstOption = versionItems[0]
  const draft = {
    version: existing.version ?? currentOption?.value ?? firstOption?.value ?? String(options.versions?.[0] || '').trim(),
    family: existing.family ?? options.selected_family ?? String(options.families?.[0]?.value || '').trim(),
  }
  ;(options.install_options?.fields || []).forEach((field) => {
    const draftKey = snakeToCamel(field.key)
    draft[draftKey] = existing[draftKey] ?? defaults[field.key] ?? Boolean(field.default)
  })
  return draft
}

function extractRuntimeFamily(version) {
  const match = String(version || '').trim().match(/^(\d+\.\d+)/)
  return match ? match[1] : ''
}

export default function SystemInfo() {
  const { refreshTick, showNotification } = useApp()
  const [sections, setSections] = useState(INITIAL_DATA)
  const [loading, setLoading] = useState(INITIAL_LOADING)
  const [errors, setErrors] = useState(INITIAL_ERRORS)
  const [loaded, setLoaded] = useState(INITIAL_LOADED)
  const [pageLoading, setPageLoading] = useState(false)
  const [installingRuntime, setInstallingRuntime] = useState('')
  const [visibleRuntimeCount, setVisibleRuntimeCount] = useState(0)
  const [expandedRuntimeKey, setExpandedRuntimeKey] = useState('')
  const [runtimeOptionsByKey, setRuntimeOptionsByKey] = useState({})
  const [runtimeOptionsLoading, setRuntimeOptionsLoading] = useState('')
  const [runtimeOptionsError, setRuntimeOptionsError] = useState('')
  const [runtimeDrafts, setRuntimeDrafts] = useState({})
  const requestRef = useRef(0)

  const hasAnyData = useMemo(() => (
    Boolean(sections.os || sections.cpu || sections.memory)
    || sections.env.length > 0
    || sections.runtime.length > 0
    || sections.packages.length > 0
  ), [sections])

  const loadSection = useCallback(async (sectionKey, requestId) => {
    const config = SECTION_CONFIG[sectionKey]
    if (!config) return null

    setLoading((prev) => ({ ...prev, [sectionKey]: true }))
    try {
      const payload = await getSystemInfoSection(config.path)
      if (requestRef.current !== requestId) return null

      const value = config.type === 'items' ? (payload.items || []) : payload
      if (sectionKey === 'packages' && value.length === 0) {
        throw new Error('No package manifests were found for this running build.')
      }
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
    setVisibleRuntimeCount(0)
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

  useEffect(() => {
    setVisibleRuntimeCount(0)
    if (!sections.runtime.length) return undefined

    let cancelled = false
    const timers = sections.runtime.map((_, index) => window.setTimeout(() => {
      if (!cancelled) {
        setVisibleRuntimeCount((current) => Math.max(current, index + 1))
      }
    }, 110 * (index + 1)))

    return () => {
      cancelled = true
      timers.forEach((timerId) => window.clearTimeout(timerId))
    }
  }, [sections.runtime])

  const expandedRuntime = useMemo(
    () => sections.runtime.find((runtime) => runtime.key === expandedRuntimeKey) || null,
    [expandedRuntimeKey, sections.runtime],
  )

  function setRuntimeDraft(runtimeKey, updater) {
    setRuntimeDrafts((prev) => {
      const current = prev[runtimeKey] || buildRuntimeDraft({ key: runtimeKey }, {}, {})
      const next = typeof updater === 'function' ? updater(current) : updater
      return { ...prev, [runtimeKey]: next }
    })
  }

  async function handleInstallRuntime(runtime) {
    const action = runtime?.install_action
    if (!action || !action.id) return

    setInstallingRuntime(runtime.key)
    try {
      const result = await runAssistantAction('system_info', action.id, {
        approved: true,
        asAdmin: Boolean(action.requires_admin),
        params: action.params || {},
      })

      showNotification(
        result.output || `${action.label} was started.`,
        result.status === 'failed' ? 'error' : 'success',
      )

      window.setTimeout(() => {
        const currentRequest = requestRef.current
        void loadSection('runtime', currentRequest)
      }, result.status === 'admin_requested' ? 6000 : 2500)
    } catch (error) {
      showNotification(error.message || `Could not start ${runtime.name} installation.`, 'error')
    } finally {
      setInstallingRuntime('')
    }
  }

  async function handleOpenRuntimeUpdater(runtime) {
    if (!runtime?.key || !runtime.update_action) return

    if (expandedRuntimeKey === runtime.key) {
      setExpandedRuntimeKey('')
      setRuntimeOptionsError('')
      return
    }

    setExpandedRuntimeKey(runtime.key)
    setRuntimeOptionsError('')

    if (runtimeOptionsByKey[runtime.key]) {
      return
    }

    setRuntimeOptionsLoading(runtime.key)
    try {
      const options = await getRuntimeVersionOptions(runtime.key, {
        currentVersion: runtime.version,
      })
      setRuntimeOptionsByKey((prev) => ({ ...prev, [runtime.key]: options }))
      setRuntimeDrafts((prev) => ({
        ...prev,
        [runtime.key]: buildRuntimeDraft(runtime, options, prev[runtime.key] || {}),
      }))
    } catch (error) {
      setRuntimeOptionsError(error.message || `Could not load versions for ${runtime.name}.`)
    } finally {
      setRuntimeOptionsLoading((current) => (current === runtime.key ? '' : current))
    }
  }

  async function handleRuntimeFamilyChange(runtime, family) {
    if (!runtime?.key) return

    setRuntimeOptionsLoading(runtime.key)
    setRuntimeOptionsError('')
    try {
      const options = await getRuntimeVersionOptions(runtime.key, {
        currentVersion: runtime.version,
        family,
      })
      setRuntimeOptionsByKey((prev) => ({ ...prev, [runtime.key]: options }))
      setRuntimeDrafts((prev) => ({
        ...prev,
        [runtime.key]: buildRuntimeDraft(runtime, options, {
          ...(prev[runtime.key] || {}),
          family,
        }),
      }))
    } catch (error) {
      setRuntimeOptionsError(error.message || `Could not load versions for ${runtime.name}.`)
    } finally {
      setRuntimeOptionsLoading((current) => (current === runtime.key ? '' : current))
    }
  }

  async function handleUpdateRuntime(runtime) {
    const action = runtime?.update_action
    if (!action || !action.id) return

    const options = runtimeOptionsByKey[runtime.key] || { install_options: { fields: [] } }
    const draft = runtimeDrafts[runtime.key] || buildRuntimeDraft(runtime, options, {})
    const optionParams = {}
    ;(options.install_options?.fields || []).forEach((field) => {
      const draftKey = snakeToCamel(field.key)
      optionParams[field.key] = Boolean(draft[draftKey])
    })
    setInstallingRuntime(runtime.key)
    try {
      const result = await runAssistantAction('system_info', action.id, {
        approved: true,
        asAdmin: Boolean(action.requires_admin),
        params: {
          ...(action.params || {}),
          version: draft.version || '',
          family: draft.family || '',
          ...optionParams,
        },
      })

      showNotification(
        result.output || `${action.label} was started.`,
        result.status === 'failed' ? 'error' : 'success',
      )

      window.setTimeout(() => {
        const currentRequest = requestRef.current
        void loadSection('runtime', currentRequest)
      }, result.status === 'admin_requested' ? 6000 : 2500)
    } catch (error) {
      showNotification(error.message || `Could not start ${runtime.name} update.`, 'error')
    } finally {
      setInstallingRuntime('')
    }
  }

  const visibleRuntimeItems = sections.runtime.slice(0, visibleRuntimeCount)
  const runtimeSkeletonCount = loading.runtime && sections.runtime.length === 0
    ? 8
    : Math.max(0, sections.runtime.length - visibleRuntimeItems.length)

  return (
    <div className="space-y-5 animate-fade-in max-w-4xl">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="text-[10px] font-mono text-[#00F5D4]">// SYSTEM INFORMATION</div>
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
          Loading system information in stages. Faster sections will appear first while CPU and runtime checks continue in the background.
        </div>
      )}

      {SECTION_KEYS.some((sectionKey) => errors[sectionKey]) && (
        <div className="card px-4 py-3 text-xs font-mono text-[#FFB86B] border-[#FFB86B]/20">
          Some sections are still loading slowly or failed once. The page will keep showing every section that completed successfully.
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

      {false && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="card p-4 min-h-[260px]">
          <div className="flex items-center gap-2 mb-3">
            <AlertTriangle size={13} className="text-[#FFD166]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Repair Signals</span>
            {loading.signals && <Loader2 size={11} className="text-[#4A5568] animate-spin ml-auto" />}
          </div>

          {sections.signals ? (
            <div className="space-y-3">
              <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] px-3 py-3 text-xs text-[#E8ECF4] leading-relaxed">
                {sections.signals.summary}
              </div>

              <div className="grid gap-3">
                <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-3">
                  <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-2">EVENT VIEWER</div>
                  {sections.signals.event_viewer?.length > 0 ? sections.signals.event_viewer.slice(0, 3).map((entry, index) => (
                    <div key={`signal-event-${index}`} className={`${index < Math.min(sections.signals.event_viewer.length, 3) - 1 ? 'border-b border-[#1E2433] pb-2 mb-2' : ''}`}>
                      <div className="text-[11px] text-[#E8ECF4]">{entry.provider || entry.log_name || 'Event'}</div>
                      <div className="text-[10px] font-mono text-[#4A5568] mt-1">{entry.level || 'signal'} • event {entry.event_id || 'n/a'}</div>
                      <div className="text-[11px] text-[#AAB4C5] mt-2 leading-relaxed">{entry.message}</div>
                    </div>
                  )) : (
                    <div className="text-[11px] font-mono text-[#4A5568]">No recent Event Viewer signal stood out.</div>
                  )}
                </div>

                <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-3">
                  <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-2">RECENT CHANGES</div>
                  {sections.signals.recent_changes?.length > 0 ? sections.signals.recent_changes.slice(0, 3).map((entry, index) => (
                    <div key={`signal-change-${index}`} className={`${index < Math.min(sections.signals.recent_changes.length, 3) - 1 ? 'border-b border-[#1E2433] pb-2 mb-2' : ''}`}>
                      <div className="text-[11px] text-[#E8ECF4]">{entry.title || entry.kind}</div>
                      <div className="text-[10px] font-mono text-[#4A5568] mt-1">{entry.kind || 'change'} • {entry.installed_on ? new Date(entry.installed_on).toLocaleString() : 'recent'}</div>
                      <div className="text-[11px] text-[#AAB4C5] mt-2 leading-relaxed">{entry.description || entry.detail || 'Recent system change detected.'}</div>
                    </div>
                  )) : (
                    <div className="text-[11px] font-mono text-[#4A5568]">No recent update or installer event stood out.</div>
                  )}
                </div>
              </div>
            </div>
          ) : errors.signals ? (
            <div className="text-xs font-mono text-[#FF4D4D]">{errors.signals}</div>
          ) : (
            <div className="space-y-3">
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <div className="h-16 rounded-lg bg-[#121826] animate-pulse" />
            </div>
          )}
        </div>

        <div className="card p-4 min-h-[260px]">
          <div className="flex items-center gap-2 mb-3">
            <Wrench size={13} className="text-[#06D6A0]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Driver Resolver</span>
            {loading.drivers && <Loader2 size={11} className="text-[#4A5568] animate-spin ml-auto" />}
          </div>

          {sections.drivers ? (
            <div className="space-y-3">
              <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] px-3 py-3 text-xs text-[#E8ECF4] leading-relaxed">
                {sections.drivers.summary}
              </div>

              {sections.drivers.quick_actions?.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {sections.drivers.quick_actions.map((action) => (
                    <button
                      key={action.id}
                      type="button"
                      onClick={() => handleSystemQuickAction(action)}
                      disabled={systemActionBusy === action.id}
                      className="inline-flex items-center gap-2 rounded-lg border border-[#1E2433] bg-[#0A0C10] px-3 py-2 text-[10px] font-mono text-[#AAB4C5] hover:border-[#06D6A0]/25 hover:text-[#E8ECF4] transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      {systemActionBusy === action.id ? <Loader2 size={11} className="animate-spin" /> : <Wrench size={11} />}
                      {action.label}
                    </button>
                  ))}
                </div>
              )}

              <div className="space-y-2">
                {sections.drivers.devices?.length > 0 ? sections.drivers.devices.map((device, index) => (
                  <div key={`${device.hardware_id || device.device_name}-${index}`} className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-3 space-y-2">
                    <div className="flex items-center justify-between gap-3 flex-wrap">
                      <div>
                        <div className="text-xs text-[#E8ECF4] break-words">{device.device_name}</div>
                        <div className="text-[10px] font-mono text-[#4A5568] mt-1">
                          {device.pnp_class || 'device'} • {device.status || 'Unknown'}{device.error_code ? ` • code ${device.error_code}` : ''}
                        </div>
                      </div>
                      <div className={`inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[10px] font-mono ${
                        device.problem
                          ? 'border-[#FF4D4D]/25 bg-[#FF4D4D]/10 text-[#FF7B7B]'
                          : 'border-[#06D6A0]/25 bg-[#06D6A0]/10 text-[#7BE3C2]'
                      }`}>
                        {device.problem ? 'needs attention' : 'healthy'}
                      </div>
                    </div>
                    {device.manufacturer && (
                      <div className="text-[11px] text-[#AAB4C5]">Manufacturer: {device.manufacturer}</div>
                    )}
                    {device.hardware_id && (
                      <div className="text-[10px] font-mono text-[#4A5568] break-all">{device.hardware_id}</div>
                    )}
                    {device.resources?.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {device.resources.map((resource, resourceIndex) => (
                          <a
                            key={`${device.device_name}-${resource.url}-${resourceIndex}`}
                            href={resource.url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-[#1E2433] bg-[#05070A] px-2.5 py-1.5 text-[10px] font-mono text-[#AAB4C5] hover:border-[#06D6A0]/25 hover:text-[#E8ECF4] transition-colors"
                          >
                            <ExternalLink size={11} />
                            {resource.label}
                          </a>
                        ))}
                      </div>
                    )}
                  </div>
                )) : (
                  <div className="text-[11px] font-mono text-[#4A5568]">No device data is available yet.</div>
                )}
              </div>
            </div>
          ) : errors.drivers ? (
            <div className="text-xs font-mono text-[#FF4D4D]">{errors.drivers}</div>
          ) : (
            <div className="space-y-3">
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <InfoRowSkeleton />
              <div className="h-16 rounded-lg bg-[#121826] animate-pulse" />
            </div>
          )}
        </div>
        </div>
      )}

      <div>
        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">INSTALLED RUNTIMES</div>
        <div className="card overflow-hidden">
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4">
            {visibleRuntimeItems.map((runtime, index) => {
              const installAction = runtime.install_action
              const updateAction = runtime.update_action
              const isInstalling = installingRuntime === runtime.key
              const isMissing = runtime.status !== 'ok'
              const isExpanded = expandedRuntimeKey === runtime.key
              return (
                <div
                  key={runtime.key || runtime.name}
                  className={`flex items-center gap-3 px-4 py-3 ${index % 4 !== 3 ? 'md:border-r border-[#1E2433]' : ''} ${index < Math.max(visibleRuntimeItems.length - 4, 0) ? 'md:border-b border-[#1E2433]' : ''} border-b md:border-b-0 last:border-b-0 ${isExpanded ? 'bg-[#0C1017]' : ''}`}
                >
                  {runtime.status === 'ok'
                    ? <CheckCircle size={12} className="text-[#06D6A0] flex-shrink-0" />
                    : <XCircle size={12} className="text-[#FF4D4D] flex-shrink-0" />
                  }
                  <div className="min-w-0 flex-1">
                    <div className="text-xs text-[#E8ECF4]">{runtime.name}</div>
                    <div className="text-[10px] font-mono text-[#4A5568] truncate">
                      {isInstalling ? 'Starting install...' : runtime.version}
                    </div>
                  </div>
                  {isMissing && installAction && (
                    <button
                      type="button"
                      onClick={() => handleInstallRuntime(runtime)}
                      disabled={isInstalling}
                      title={installAction.label}
                      className="inline-flex items-center justify-center h-7 w-7 rounded border border-[#1E2433] bg-[#0C1017] text-[#7DD3FC] hover:border-[#38BDF8] hover:text-[#BAE6FD] transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      {isInstalling ? <Loader2 size={12} className="animate-spin" /> : <Download size={12} />}
                    </button>
                  )}
                  {!isMissing && updateAction && (
                    <button
                      type="button"
                      onClick={() => handleOpenRuntimeUpdater(runtime)}
                      disabled={isInstalling || runtimeOptionsLoading === runtime.key}
                      title={`Choose a version for ${runtime.name}`}
                      className="inline-flex items-center justify-center h-7 w-7 rounded border border-[#1E2433] bg-[#0C1017] text-[#B794F4] hover:border-[#A855F7] hover:text-[#E9D5FF] transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      {runtimeOptionsLoading === runtime.key ? <Loader2 size={12} className="animate-spin" /> : <ChevronsUp size={12} />}
                    </button>
                  )}
                </div>
              )
            })}
            {Array.from({ length: runtimeSkeletonCount }).map((_, index) => (
              <RuntimeTileSkeleton key={`runtime-skeleton-${index}`} />
            ))}
          </div>
          {expandedRuntime && (
            <div className="border-t border-[#1E2433] bg-[#0C1017] px-4 py-4 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <div className="text-xs font-display font-semibold text-[#E8ECF4]">{expandedRuntime.name} version manager</div>
                  <div className="text-[10px] font-mono text-[#4A5568]">
                    Current: {expandedRuntime.version}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setExpandedRuntimeKey('')
                    setRuntimeOptionsError('')
                  }}
                  className="inline-flex items-center justify-center h-7 w-7 rounded border border-[#1E2433] text-[#8892A4] hover:text-[#E8ECF4] hover:border-[#2A3244] transition-colors"
                >
                  <X size={12} />
                </button>
              </div>

              {runtimeOptionsError && (
                <div className="text-xs font-mono text-[#FF4D4D]">{runtimeOptionsError}</div>
              )}

              {runtimeOptionsLoading === expandedRuntime.key && !runtimeOptionsByKey[expandedRuntime.key] ? (
                <div className="flex items-center gap-2 text-xs font-mono text-[#4A5568]">
                  <Loader2 size={12} className="animate-spin" />
                  Loading available versions...
                </div>
              ) : (
                (() => {
                  const options = runtimeOptionsByKey[expandedRuntime.key] || {
                    versions: [],
                    version_items: [],
                    families: [],
                    selected_family: '',
                    current_version: '',
                    install_options: { supported: false, defaults: {} },
                    note: '',
                    side_by_side_supported: false,
                  }
                  const draft = runtimeDrafts[expandedRuntime.key] || buildRuntimeDraft(expandedRuntime, options, {})
                  const versionItems = options.version_items?.length
                    ? options.version_items
                    : (options.versions || []).map((version) => ({
                      value: version,
                      label: version,
                      is_current: version === options.current_version,
                    }))
                  const isPythonRuntime = expandedRuntime.key === 'python'
                  return (
                    <>
                      <div className="flex items-center justify-between gap-3 flex-wrap">
                        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">
                          CURRENT VERSION
                        </div>
                        <div className="inline-flex items-center gap-2 rounded-full border border-[#1E2433] bg-[#0B0F16] px-3 py-1 text-[10px] font-mono text-[#C9D2E3]">
                          <span className="text-[#4A5568]">installed</span>
                          <span>{options.current_version || expandedRuntime.version}</span>
                        </div>
                      </div>

                      {isPythonRuntime && options.families?.length > 0 && (
                        <label className="space-y-2">
                          <span className="text-[10px] font-mono text-[#4A5568] tracking-widest">PYTHON FAMILY</span>
                          <select
                            value={draft.family || options.selected_family || ''}
                            onChange={(event) => {
                              const nextFamily = event.target.value
                              setRuntimeDraft(expandedRuntime.key, (current) => ({
                                ...current,
                                family: nextFamily,
                                version: '',
                              }))
                              void handleRuntimeFamilyChange(expandedRuntime, nextFamily)
                            }}
                            className="w-full rounded-lg border border-[#1E2433] bg-[#0B0F16] px-3 py-2 text-sm text-[#E8ECF4] focus:border-[#3B82F6] outline-none"
                          >
                            {options.families.map((familyOption) => (
                              <option key={familyOption.value} value={familyOption.value}>
                                {familyOption.value === extractRuntimeFamily(options.current_version)
                                  ? `${familyOption.label} (installed family)`
                                  : familyOption.label}
                              </option>
                            ))}
                          </select>
                        </label>
                      )}

                      <div className="grid grid-cols-1 md:grid-cols-[1fr_auto] gap-3 items-end">
                        <label className="space-y-2">
                          <span className="text-[10px] font-mono text-[#4A5568] tracking-widest">CHOOSE VERSION</span>
                          <select
                            value={draft.version}
                            onChange={(event) => setRuntimeDraft(expandedRuntime.key, (current) => ({
                              ...current,
                              version: event.target.value,
                            }))}
                            className="w-full rounded-lg border border-[#1E2433] bg-[#0B0F16] px-3 py-2 text-sm text-[#E8ECF4] focus:border-[#3B82F6] outline-none"
                          >
                            {versionItems.length > 0 ? (
                              versionItems.map((versionItem) => (
                                <option key={versionItem.value} value={versionItem.value}>{versionItem.label}</option>
                              ))
                            ) : (
                              <option value="">Latest available</option>
                            )}
                          </select>
                        </label>

                        <button
                          type="button"
                          onClick={() => handleUpdateRuntime(expandedRuntime)}
                          disabled={installingRuntime === expandedRuntime.key}
                          className="inline-flex items-center justify-center gap-2 rounded-lg border border-[#A855F7]/30 bg-[#A855F7]/10 px-3 py-2 text-xs font-mono text-[#E9D5FF] hover:bg-[#A855F7]/20 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          {installingRuntime === expandedRuntime.key ? <Loader2 size={12} className="animate-spin" /> : <ChevronsUp size={12} />}
                          Install selected version
                        </button>
                      </div>

                      {options.install_options?.fields?.length > 0 && (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                          {options.install_options.fields.map((field) => {
                            const draftKey = snakeToCamel(field.key)
                            const disabled = field.key === 'launcher_all_users' && !draft.includeLauncher
                            const fullWidth = field.key === 'keep_existing'
                            return (
                              <label
                                key={field.key}
                                className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs ${
                                  disabled
                                    ? 'border-[#2A3244] bg-[#0B0F16]/60 text-[#6B7280]'
                                    : 'border-[#1E2433] bg-[#0B0F16] text-[#C9D2E3]'
                                } ${fullWidth ? 'md:col-span-2' : ''}`}
                              >
                                <input
                                  type="checkbox"
                                  className="mt-0.5 accent-[#A855F7]"
                                  checked={Boolean(draft[draftKey])}
                                  disabled={disabled}
                                  onChange={(event) => setRuntimeDraft(expandedRuntime.key, (current) => {
                                    const next = {
                                      ...current,
                                      [draftKey]: event.target.checked,
                                    }
                                    if (field.key === 'include_launcher' && !event.target.checked) {
                                      next.associateFiles = false
                                      next.launcherAllUsers = false
                                    }
                                    return next
                                  })}
                                />
                                <span>{field.label}</span>
                              </label>
                            )
                          })}
                        </div>
                      )}

                      <div className="text-[11px] text-[#8892A4]">
                        {options.note || 'Version discovery uses winget when available. If the selected package does not support side-by-side installs, Windows will usually replace the older version.'}
                      </div>
                      {isPythonRuntime && (
                        <div className="text-[11px] text-[#6F7B90]">
                          Python-specific note: the official installer exposes file associations, shortcuts, debug binaries, symbols, launcher behavior, and PATH changes. There is no separate official “context menu” checkbox, so file associations are the closest supported equivalent here.
                        </div>
                      )}
                    </>
                  )
                })()
              )}
            </div>
          )}
          {errors.runtime && !sections.runtime.length && (
            <div className="px-4 py-3 text-xs font-mono text-[#FF4D4D] border-t border-[#1E2433]">{errors.runtime}</div>
          )}
        </div>
      </div>

      <div>
        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">KEY PACKAGES</div>
        <div className="card overflow-hidden">
          {sections.packages.length > 0 ? (
            sections.packages.map((pkg, index) => (
              <div key={pkg.name} className={`flex items-center justify-between px-4 py-2.5 ${index < sections.packages.length - 1 ? 'border-b border-[#1E2433]' : ''}`}>
                <div className="flex items-center gap-2">
                  <Package size={11} className="text-[#3B82F6]" />
                  <span className="text-xs font-mono text-[#E8ECF4]">{pkg.name}</span>
                </div>
                <span className="text-[10px] font-mono text-[#4A5568]">v{pkg.version}</span>
              </div>
            ))
          ) : errors.packages ? (
            <div className="px-4 py-3 text-xs font-mono text-[#FF4D4D]">{errors.packages}</div>
          ) : (
            <>
              <PackageRowSkeleton />
              <PackageRowSkeleton />
              <PackageRowSkeleton />
              <PackageRowSkeleton />
            </>
          )}
        </div>
      </div>
    </div>
  )
}
