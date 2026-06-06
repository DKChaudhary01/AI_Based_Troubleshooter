import React, { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  HardDrive,
  Info,
  Loader2,
  RefreshCw,
  Rocket,
  ShieldAlert,
  Sparkles,
  Trash2,
} from 'lucide-react'
import DeepCleanPlanner from '../components/DeepCleanPlanner'
import { getOptimizerOverview, runOptimizerTasks } from '../utils/api'
import { useApp } from '../utils/AppContext'

function SkeletonBlock({ className = '' }) {
  return <div className={`animate-pulse rounded bg-[#121826] ${className}`.trim()} />
}

function formatBytes(value) {
  const size = Number(value || 0)
  if (!Number.isFinite(size) || size <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let current = size
  let unitIndex = 0
  while (current >= 1024 && unitIndex < units.length - 1) {
    current /= 1024
    unitIndex += 1
  }
  return `${current.toFixed(current >= 10 || unitIndex === 0 ? 0 : 1)} ${units[unitIndex]}`
}

function SectionCard({ title, subtitle, children, actions = null }) {
  return (
    <div className="card p-4 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-sm font-display font-semibold text-[#E8ECF4]">{title}</div>
          {subtitle && <div className="mt-1 text-[11px] leading-relaxed text-[#6D7A90]">{subtitle}</div>}
        </div>
        {actions}
      </div>
      {children}
    </div>
  )
}

function ResultBadge({ status }) {
  const normalized = String(status || '').toLowerCase()
  const tone = normalized === 'completed'
    ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
    : normalized === 'partial'
      ? 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFE6A6]'
      : normalized === 'admin_requested'
        ? 'border-[#4F8CFF]/30 bg-[#4F8CFF]/10 text-[#BCD3FF]'
        : 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FFB3B3]'
  return <span className={`rounded-full border px-2 py-1 text-[10px] font-mono ${tone}`}>{normalized || 'unknown'}</span>
}

function SectionCardSkeleton({ lines = 3 }) {
  return (
    <div className="card p-4 space-y-4 animate-pulse">
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-2">
          <SkeletonBlock className="h-4 w-32" />
          <SkeletonBlock className="h-3 w-56" />
        </div>
        <div className="h-4 w-4 rounded bg-[#121826]" />
      </div>
      <div className="space-y-3">
        {Array.from({ length: lines }).map((_, index) => (
          <div key={`optimizer-skeleton-${index}`} className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3 space-y-2">
            <SkeletonBlock className="h-3.5 w-36" />
            <SkeletonBlock className="h-2.5 w-24" />
          </div>
        ))}
      </div>
    </div>
  )
}

export default function Optimizer() {
  const { showNotification, refreshEverything } = useApp()
  const [overview, setOverview] = useState(null)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [runJunkCleanup, setRunJunkCleanup] = useState(true)
  const [selectedProcessIds, setSelectedProcessIds] = useState([])
  const [selectedRegistryIds, setSelectedRegistryIds] = useState([])
  const [results, setResults] = useState([])

  async function refresh() {
    setLoading(true)
    try {
      const data = await getOptimizerOverview()
      setOverview(data)
      setError('')
    } catch (err) {
      setError(err.message || 'Unable to scan the optimizer targets right now.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  const selectedSummary = useMemo(() => {
    return {
      junk: runJunkCleanup,
      processes: selectedProcessIds.length,
      registry: selectedRegistryIds.length,
    }
  }, [runJunkCleanup, selectedProcessIds, selectedRegistryIds])

  function toggleProcess(pid) {
    setSelectedProcessIds((prev) => (
      prev.includes(pid) ? prev.filter((value) => value !== pid) : [...prev, pid]
    ))
  }

  function toggleRegistry(id) {
    setSelectedRegistryIds((prev) => (
      prev.includes(id) ? prev.filter((value) => value !== id) : [...prev, id]
    ))
  }

  async function handleRunSelected() {
    if (!runJunkCleanup && selectedProcessIds.length === 0 && selectedRegistryIds.length === 0) {
      showNotification('Choose at least one optimizer task first.', 'error')
      return
    }

    setRunning(true)
    try {
      const data = await runOptimizerTasks({
        runJunkCleanup,
        processIds: selectedProcessIds,
        registryEntryIds: selectedRegistryIds,
      })
      setOverview(data.overview)
      setResults(data.results || [])
      setSelectedProcessIds((prev) => prev.filter((pid) => (data.overview?.idle_processes || []).some((item) => item.pid === pid)))
      setSelectedRegistryIds((prev) => prev.filter((id) => (data.overview?.stale_registry_entries || []).some((item) => item.id === id)))
      await refreshEverything({ silent: true })
      const adminRequested = (data.results || []).some((item) => item.admin_requested || item.status === 'admin_requested')
      showNotification(
        adminRequested
          ? 'Optimizer started. Approve the UAC prompt if Windows asks for it, then refresh the page.'
          : 'Optimizer run finished. The scan has been refreshed.',
      )
    } catch (err) {
      showNotification(err.message || 'Optimizer run failed.', 'error')
    } finally {
      setRunning(false)
    }
  }

  const drives = overview?.drives || []
  const junk = overview?.junk || { estimated_bytes: 0, estimated_human: '0 B', locations: [] }
  const idleProcesses = overview?.idle_processes || []
  const staleEntries = overview?.stale_registry_entries || []
  const lowSpaceDrive = drives.reduce((worst, drive) => {
    if (!worst) return drive
    return (drive.free_percent || 0) < (worst.free_percent || 0) ? drive : worst
  }, null)
  const showOptimizerSkeleton = loading && !overview
  const optimizerInfoText = 'Ctrl+6 opens Optimizer. Quick cleanup stays lightweight by default, while process trimming and uninstall cleanup remain opt-in.'

  return (
    <div className="w-full space-y-5 animate-fade-in">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <div className="text-[10px] font-mono text-[#00F5D4]">// PERFORMANCE OPTIMIZER</div>
          <div className="mt-1 flex items-center gap-2">
            <div className="text-xl font-display font-bold text-[#E8ECF4]">Free space, background load, stale entries</div>
            <div className="group relative">
              <button
                type="button"
                className="flex h-6 w-6 items-center justify-center rounded-full border border-[#00F5D4]/24 bg-[#0A171D] text-[#00F5D4] transition-colors hover:border-[#00F5D4]/42"
                aria-label="Optimizer help"
              >
                <Info size={12} />
              </button>
              <div className="pointer-events-none invisible absolute left-full top-1/2 z-20 ml-3 w-[280px] -translate-y-1/2 rounded-2xl border border-[#1E2433] bg-[#091018] px-3 py-3 text-[10px] font-mono leading-relaxed text-[#B8C4D8] opacity-0 shadow-[0_18px_46px_rgba(0,0,0,0.42)] transition-all duration-150 group-hover:visible group-hover:opacity-100">
                {optimizerInfoText}
              </div>
            </div>
          </div>
          <div className="mt-1 text-sm text-[#8892A4]">Choose only the cleanup you want to run.</div>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={refresh}
            disabled={loading || running}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#8892A4] hover:border-[#2A3244] hover:text-[#E8ECF4] disabled:opacity-50"
          >
            <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
            Refresh
          </button>
          <button
            onClick={handleRunSelected}
            disabled={running || loading}
            className="inline-flex items-center gap-2 rounded-xl border border-[#00F5D4]/30 bg-[#00F5D4]/10 px-4 py-2 text-[11px] font-mono text-[#00F5D4] hover:bg-[#00F5D4]/18 disabled:opacity-50"
          >
            {running ? <Loader2 size={13} className="animate-spin" /> : <Rocket size={13} />}
            Run Selected
          </button>
        </div>
      </div>

      {error && (
        <div className="card px-4 py-3 text-xs font-mono text-[#FF4D4D] border-[#FF4D4D]/20">
          {error}
        </div>
      )}

      {showOptimizerSkeleton && (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <SectionCardSkeleton />
            <SectionCardSkeleton />
            <SectionCardSkeleton />
          </div>
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <SectionCardSkeleton lines={4} />
            <SectionCardSkeleton lines={4} />
          </div>
          <SectionCardSkeleton lines={3} />
        </>
      )}

      {!showOptimizerSkeleton && (
        <>
      <DeepCleanPlanner drives={drives} showNotification={showNotification} />

      <div className="grid grid-cols-1 xl:grid-cols-[0.95fr_1.05fr_0.8fr] gap-4">
        <SectionCard
          title="Space Snapshot"
          subtitle={lowSpaceDrive ? `${lowSpaceDrive.path} is the tightest drive right now.` : 'Live disk space across local drives.'}
          actions={<HardDrive size={14} className="text-[#FFD166]" />}
        >
          <div className="grid gap-3">
            {drives.length === 0 ? (
              <div className="text-[11px] font-mono text-[#4A5568]">No local drives were detected.</div>
            ) : drives.map((drive) => (
              <div key={drive.id} className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <div className="text-sm text-[#E8ECF4]">{drive.path}</div>
                    <div className="text-[10px] font-mono text-[#4A5568]">
                      {drive.free_human} free of {drive.total_human}
                    </div>
                  </div>
                  <div className={`rounded-full border px-2 py-1 text-[10px] font-mono ${
                    drive.free_percent <= 12
                      ? 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FFB3B3]'
                      : drive.free_percent <= 22
                        ? 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFE6A6]'
                        : 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                  }`}
                  >
                    {drive.free_percent}% free
                  </div>
                </div>
                <div className="mt-3 h-1.5 rounded-full bg-[#1E2433] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[#FFD166]"
                    style={{ width: `${100 - drive.free_percent}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </SectionCard>

        <SectionCard
          title="Quick Temp Cleanup"
          subtitle="Low-risk temp and junk cleanup."
          actions={<Sparkles size={14} className="text-[#00F5D4]" />}
        >
          <label className="flex items-start gap-3 rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3 cursor-pointer">
            <input
              type="checkbox"
              checked={runJunkCleanup}
              onChange={(event) => setRunJunkCleanup(event.target.checked)}
              className="mt-1 h-4 w-4 rounded border-[#2A3244] bg-[#121722] text-[#00F5D4] focus:ring-0"
            />
            <div className="min-w-0">
              <div className="text-sm text-[#E8ECF4]">Clean temporary and junk files</div>
              <div className="mt-1 text-[11px] leading-relaxed text-[#6D7A90]">
                Estimated reclaim right now: <span className="font-mono text-[#00F5D4]">{junk.estimated_human || formatBytes(junk.estimated_bytes)}</span>
              </div>
              <div className="mt-2 space-y-1">
                {(junk.locations || []).map((item) => (
                  <div key={item.path} className="text-[10px] font-mono text-[#4A5568] truncate">
                    {item.path} | {item.estimated_human || formatBytes(item.estimated_bytes)}
                  </div>
                ))}
              </div>
            </div>
          </label>
        </SectionCard>

        <SectionCard
          title="Selection Summary"
          subtitle="Current run scope."
          actions={<AlertTriangle size={14} className="text-[#4F8CFF]" />}
        >
          <div className="space-y-3 text-[11px] text-[#8892A4]">
            <div className="flex items-center justify-between rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3">
              <span>Temp cleanup</span>
              <span className="font-mono text-[#E8ECF4]">{selectedSummary.junk ? 'enabled' : 'off'}</span>
            </div>
            <div className="flex items-center justify-between rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3">
              <span>Background processes</span>
              <span className="font-mono text-[#E8ECF4]">{selectedSummary.processes}</span>
            </div>
            <div className="flex items-center justify-between rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3">
              <span>Stale uninstall entries</span>
              <span className="font-mono text-[#E8ECF4]">{selectedSummary.registry}</span>
            </div>
          </div>
        </SectionCard>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <SectionCard
          title="Idle App Background Processes"
          subtitle="Heavy non-system processes that look idle."
          actions={
            <div className="flex items-center gap-2">
              <button
                onClick={() => setSelectedProcessIds(idleProcesses.map((item) => item.pid))}
                className="text-[10px] font-mono text-[#4F8CFF] hover:text-[#BCD3FF]"
              >
                Select all
              </button>
              <button
                onClick={() => setSelectedProcessIds([])}
                className="text-[10px] font-mono text-[#4A5568] hover:text-[#8892A4]"
              >
                Clear
              </button>
            </div>
          }
        >
          <div className="space-y-2">
            {idleProcesses.length === 0 ? (
              <div className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-4 text-[11px] text-[#4A5568]">
                No obvious heavy background-process candidates were found right now.
              </div>
            ) : idleProcesses.map((item) => (
              <label key={item.pid} className="flex items-start gap-3 rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedProcessIds.includes(item.pid)}
                  onChange={() => toggleProcess(item.pid)}
                  className="mt-1 h-4 w-4 rounded border-[#2A3244] bg-[#121722] text-[#00F5D4] focus:ring-0"
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-3">
                    <div className="text-sm text-[#E8ECF4] truncate">{item.name}</div>
                    <div className="text-[10px] font-mono text-[#FFD166]">{item.memory_human || formatBytes(item.memory_bytes)}</div>
                  </div>
                  <div className="mt-1 text-[10px] font-mono text-[#4A5568] break-all">
                    PID {item.pid} | CPU time {item.cpu_seconds}s
                  </div>
                  {item.path && (
                    <div className="mt-1 text-[10px] font-mono text-[#4A5568] break-all">
                      {item.path}
                    </div>
                  )}
                </div>
              </label>
            ))}
          </div>
        </SectionCard>

        <SectionCard
          title="Stale Uninstall Registry Entries"
          subtitle="Leftover uninstall entries with missing paths or uninstallers."
          actions={
            <div className="flex items-center gap-2">
              <button
                onClick={() => setSelectedRegistryIds(staleEntries.map((item) => item.id))}
                className="text-[10px] font-mono text-[#4F8CFF] hover:text-[#BCD3FF]"
              >
                Select all
              </button>
              <button
                onClick={() => setSelectedRegistryIds([])}
                className="text-[10px] font-mono text-[#4A5568] hover:text-[#8892A4]"
              >
                Clear
              </button>
            </div>
          }
        >
          <div className="space-y-2">
            {staleEntries.length === 0 ? (
              <div className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-4 text-[11px] text-[#4A5568]">
                No stale uninstall registry entries stood out in the current scan.
              </div>
            ) : staleEntries.map((item) => (
              <label key={item.id} className="flex items-start gap-3 rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedRegistryIds.includes(item.id)}
                  onChange={() => toggleRegistry(item.id)}
                  className="mt-1 h-4 w-4 rounded border-[#2A3244] bg-[#121722] text-[#00F5D4] focus:ring-0"
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-3">
                    <div className="text-sm text-[#E8ECF4] truncate">{item.display_name}</div>
                    <div className={`rounded-full border px-2 py-1 text-[10px] font-mono ${
                      item.requires_admin
                        ? 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFE6A6]'
                        : 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                    }`}
                    >
                      {item.requires_admin ? 'admin' : 'user'}
                    </div>
                  </div>
                  <div className="mt-1 text-[11px] text-[#8892A4]">
                    {item.issue}
                  </div>
                  <div className="mt-1 text-[10px] font-mono text-[#4A5568] break-all">
                    {item.registry_path}
                  </div>
                  {(item.publisher || item.display_version) && (
                    <div className="mt-1 text-[10px] font-mono text-[#4A5568]">
                      {[item.publisher, item.display_version].filter(Boolean).join(' | ')}
                    </div>
                  )}
                </div>
              </label>
            ))}
          </div>
        </SectionCard>
      </div>

      <SectionCard
        title="Latest Optimizer Results"
        subtitle="The most recent run output stays here so you can review what changed."
        actions={<Trash2 size={14} className="text-[#8892A4]" />}
      >
        <div className="space-y-3">
          {results.length === 0 ? (
            <div className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-4 text-[11px] text-[#4A5568]">
              No optimizer run has been recorded in this session yet.
            </div>
          ) : results.map((item) => (
            <div key={`${item.id}-${item.status}`} className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-sm text-[#E8ECF4]">{item.label}</div>
                  <div className="mt-1 text-[11px] leading-relaxed text-[#8892A4]">{item.output}</div>
                  {item.backup_dir && (
                    <div className="mt-2 text-[10px] font-mono text-[#4A5568] break-all">
                      Backup: {item.backup_dir}
                    </div>
                  )}
                </div>
                <ResultBadge status={item.status} />
              </div>
            </div>
          ))}
        </div>
      </SectionCard>

      <div className="rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-3">
        <div className="flex items-start gap-3">
          <ShieldAlert size={15} className="text-[#4F8CFF] mt-0.5 flex-shrink-0" />
          <div className="text-[11px] leading-relaxed text-[#6D7A90]">
            Recommended path: run temp cleanup first, review the process list before closing anything, and only remove uninstall registry entries that clearly belong to apps you already removed. If Windows asks for admin during machine-wide registry cleanup, approve it only if the listed app names look correct.
          </div>
        </div>
      </div>
        </>
      )}
    </div>
  )
}
