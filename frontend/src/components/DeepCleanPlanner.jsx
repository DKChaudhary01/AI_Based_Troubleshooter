import React, { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  HardDrive,
  Info,
  Loader2,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { runDeepClean, scanDeepClean } from '../utils/api'

const RISK_MODES = [
  { id: 'ultra_safe', label: 'Ultra Safe', desc: 'minimum risk' },
  { id: 'safe', label: 'Safe', desc: 'cache only' },
  { id: 'medium', label: 'Medium', desc: 'rebuildable data' },
  { id: 'risky', label: 'Risky', desc: 'review only' },
  { id: 'admin', label: 'Admin/UAC', desc: 'needs elevation' },
]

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

function riskTone(risk) {
  if (risk === 'ultra_safe') return 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#B7FFF5]'
  if (risk === 'safe') return 'border-[#4F8CFF]/30 bg-[#4F8CFF]/10 text-[#BCD3FF]'
  if (risk === 'medium') return 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFE6A6]'
  if (risk === 'admin') return 'border-[#9B5CFF]/30 bg-[#9B5CFF]/10 text-[#DEC8FF]'
  return 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FFB3B3]'
}

function CandidateCard({ candidate, selected, onToggle }) {
  const disabled = !candidate.executable
  return (
    <label className={`group relative overflow-hidden rounded-2xl border px-4 py-4 transition ${
      selected
        ? 'border-[#00F5D4]/40 bg-[#00F5D4]/[0.07] shadow-[0_0_34px_rgba(0,245,212,0.08)]'
        : 'border-[#1E2433] bg-[#0E121A]/92 hover:border-[#2A354A]'
    } ${disabled ? 'cursor-not-allowed opacity-80' : 'cursor-pointer'}`}
    >
      <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#00F5D4]/30 to-transparent opacity-0 transition group-hover:opacity-100" />
      <div className="flex items-start gap-3">
        <input
          type="checkbox"
          checked={selected}
          disabled={disabled}
          onChange={() => onToggle(candidate.id)}
          className="mt-1 h-4 w-4 rounded border-[#2A3244] bg-[#121722] text-[#00F5D4] focus:ring-0 disabled:opacity-40"
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="text-sm font-display font-semibold text-[#F8FAFC]">{candidate.title}</div>
              <div className="mt-1 text-[11px] leading-relaxed text-[#7F8BA0]">{candidate.summary}</div>
            </div>
            <div className="text-right">
              <div className="font-mono text-sm text-[#00F5D4]">{candidate.estimated_human || formatBytes(candidate.estimated_bytes)}</div>
              <div className="mt-1 text-[9px] font-mono uppercase tracking-[0.18em] text-[#4A5568]">
                {candidate.path_count || 0} path{candidate.path_count === 1 ? '' : 's'}
              </div>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className={`rounded-full border px-2 py-1 text-[10px] font-mono ${riskTone(candidate.risk)}`}>
              {String(candidate.risk || 'safe').replace('_', ' ')}
            </span>
            {candidate.badge && (
              <span className="rounded-full border border-[#1E2433] bg-[#111824] px-2 py-1 text-[10px] font-mono text-[#8FA0BA]">
                {candidate.badge}
              </span>
            )}
            {!candidate.executable && (
              <span className="rounded-full border border-[#FFD166]/25 bg-[#FFD166]/8 px-2 py-1 text-[10px] font-mono text-[#FFE6A6]">
                plan only
              </span>
            )}
            {candidate.truncated && (
              <span className="rounded-full border border-[#4F8CFF]/25 bg-[#4F8CFF]/8 px-2 py-1 text-[10px] font-mono text-[#BCD3FF]">
                partial estimate
              </span>
            )}
          </div>
          <div className="mt-3 grid gap-2 text-[11px] leading-relaxed text-[#8892A4] md:grid-cols-2">
            <div className="rounded-xl border border-[#1E2433] bg-[#090D13] px-3 py-2">
              <span className="font-mono text-[#4F8CFF]">Why:</span> {candidate.why_recommended}
            </div>
            <div className="rounded-xl border border-[#1E2433] bg-[#090D13] px-3 py-2">
              <span className="font-mono text-[#FFD166]">Tradeoff:</span> {candidate.what_you_lose}
            </div>
          </div>
          <div className="mt-3 max-h-20 overflow-auto rounded-xl border border-[#1E2433] bg-[#080B10] px-3 py-2">
            {(candidate.paths || []).slice(0, 6).map((path) => (
              <div key={path} className="truncate text-[10px] font-mono text-[#4A5568]">{path}</div>
            ))}
            {(candidate.paths || []).length > 6 && (
              <div className="text-[10px] font-mono text-[#4F8CFF]">+{candidate.paths.length - 6} more detected paths</div>
            )}
          </div>
        </div>
      </div>
    </label>
  )
}

function ScanStage({ active }) {
  const stages = ['Drive map', 'Cache graph', 'Risk filter', 'AI summary']
  return (
    <div className={`deep-clean-radar rounded-3xl border border-[#1E2433] bg-[#090D13] p-4 ${active ? 'deep-clean-radar-active' : ''}`}>
      <div className="flex items-center justify-between gap-4">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-[0.26em] text-[#00F5D4]">Deep clean scan</div>
          <div className="mt-2 text-sm font-display font-semibold text-[#F8FAFC]">
            {active ? 'Mapping caches, apps, build outputs, and risk boundaries...' : 'Ready to scan this machine'}
          </div>
        </div>
        <div className="relative h-14 w-14 shrink-0 rounded-2xl border border-[#00F5D4]/25 bg-[#00F5D4]/10">
          <Search size={22} className={`absolute left-4 top-4 text-[#00F5D4] ${active ? 'animate-ping opacity-45' : 'opacity-60'}`} />
          <Search size={22} className="absolute left-4 top-4 text-[#B7FFF5]" />
        </div>
      </div>
      <div className="mt-4 grid grid-cols-4 gap-2">
        {stages.map((label, index) => (
          <div key={label} className="rounded-2xl border border-[#1E2433] bg-[#101722] px-3 py-3">
            <div className="deep-clean-progress-track">
              <div
                className={`deep-clean-progress-fill ${active ? 'is-active' : ''}`}
                style={{ '--scan-delay': `${index * 0.16}s` }}
              />
            </div>
            <div className="mt-2 text-[10px] font-mono text-[#6D7A90]">{label}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

export default function DeepCleanPlanner({ drives = [], showNotification }) {
  const [drive, setDrive] = useState('')
  const [riskMode, setRiskMode] = useState('safe')
  const [scan, setScan] = useState(null)
  const [selectedIds, setSelectedIds] = useState([])
  const [runResult, setRunResult] = useState(null)
  const [scanning, setScanning] = useState(false)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (drive || drives.length === 0) return
    const lowestFree = [...drives].sort((a, b) => (a.free_percent || 100) - (b.free_percent || 100))[0]
    setDrive(lowestFree?.path || 'C:\\')
  }, [drive, drives])

  const candidates = scan?.candidates || []
  const selectedCandidates = useMemo(
    () => candidates.filter((item) => selectedIds.includes(item.id)),
    [candidates, selectedIds],
  )
  const selectedBytes = selectedCandidates.reduce((sum, item) => sum + Number(item.estimated_bytes || 0), 0)
  const executableIds = candidates.filter((item) => item.executable).map((item) => item.id)
  const guardrails = scan?.planner?.guardrails || [
    'Personal folders are review-only.',
    'Windows component stores are blocked.',
    'Cache paths are discovered dynamically.',
  ]

  function toggleCandidate(id) {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]))
  }

  async function handleScan() {
    setScanning(true)
    setRunResult(null)
    setError('')
    try {
      const data = await scanDeepClean({ drive, riskMode })
      setScan(data)
      setSelectedIds((data.candidates || []).filter((item) => item.selected_by_default).map((item) => item.id))
      showNotification?.(`Deep Clean scan found ${(data.candidates || []).length} cleanup paths.`)
    } catch (err) {
      const message = err.message || 'Deep Clean scan failed.'
      setError(message)
      showNotification?.(message, 'error')
    } finally {
      setScanning(false)
    }
  }

  async function handleRun() {
    if (!scan?.scan_id || selectedIds.length === 0) {
      showNotification?.('Select at least one executable Deep Clean item first.', 'error')
      return
    }
    setRunning(true)
    setError('')
    try {
      const data = await runDeepClean({ scanId: scan.scan_id, candidateIds: selectedIds })
      setRunResult(data)
      showNotification?.(`Deep Clean recovered ${data.reclaimed_human || formatBytes(data.reclaimed_bytes)}.`)
    } catch (err) {
      const message = err.message || 'Deep Clean run failed.'
      setError(message)
      showNotification?.(message, 'error')
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="deep-clean-shell relative overflow-hidden rounded-[28px] border border-[#1E2433] bg-[#0D1119] p-5 shadow-[0_24px_80px_rgba(0,0,0,0.28)]">
      <div className="pointer-events-none absolute -right-24 -top-24 h-64 w-64 rounded-full bg-[#00F5D4]/10 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-28 left-1/4 h-72 w-72 rounded-full bg-[#4F8CFF]/10 blur-3xl" />

      <div className="relative z-10 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-[10px] font-mono uppercase tracking-[0.24em] text-[#00F5D4]">
            <Sparkles size={13} />
            AI Deep Clean
          </div>
          <div className="mt-2 flex items-center gap-2">
            <h2 className="text-xl font-display font-bold text-[#F8FAFC]">Smart cleanup with clear risk lanes</h2>
            <div className="group relative">
              <button
                type="button"
                className="flex h-6 w-6 items-center justify-center rounded-full border border-[#00F5D4]/24 bg-[#0A171D] text-[#00F5D4] transition-colors hover:border-[#00F5D4]/42"
                aria-label="Deep Clean guardrails"
              >
                <Info size={12} />
              </button>
              <div className="pointer-events-none invisible absolute left-full top-1/2 z-20 ml-3 w-[280px] -translate-y-1/2 rounded-2xl border border-[#1E2433] bg-[#091018] px-3 py-3 text-[10px] font-mono leading-relaxed text-[#B8C4D8] opacity-0 shadow-[0_18px_46px_rgba(0,0,0,0.42)] transition-all duration-150 group-hover:visible group-hover:opacity-100">
                <div className="mb-2 text-[10px] uppercase tracking-[0.18em] text-[#FFD166]">Guardrails</div>
                {guardrails.map((item) => (
                  <div key={item} className="mt-1">{item}</div>
                ))}
              </div>
            </div>
          </div>
          <p className="mt-1 max-w-3xl text-sm leading-relaxed text-[#8892A4]">
            Scan the drive, review the best candidates, and only run the items you want.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={drive}
            onChange={(event) => setDrive(event.target.value)}
            className="rounded-2xl border border-[#1E2433] bg-[#0A0F17] px-3 py-2 text-xs font-mono text-[#E8ECF4] outline-none focus:border-[#00F5D4]/40"
          >
            {(drives.length ? drives : [{ path: 'C:\\', free_human: '' }]).map((item) => (
              <option key={item.path} value={item.path}>
                {item.path} {item.free_human ? `(${item.free_human} free)` : ''}
              </option>
            ))}
          </select>
          <button
            onClick={handleScan}
            disabled={scanning || running}
            className="inline-flex items-center gap-2 rounded-2xl border border-[#00F5D4]/35 bg-[#00F5D4]/12 px-4 py-2 text-xs font-mono text-[#B7FFF5] hover:bg-[#00F5D4]/18 disabled:opacity-50"
          >
            {scanning ? <Loader2 size={14} className="animate-spin" /> : <Search size={14} />}
            Deep Scan
          </button>
        </div>
      </div>

      <div className="relative z-10 mt-5 grid gap-4 xl:grid-cols-[1fr_360px]">
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {RISK_MODES.map((mode) => (
              <button
                key={mode.id}
                onClick={() => setRiskMode(mode.id)}
                className={`rounded-2xl border px-3 py-2 text-left transition ${
                  riskMode === mode.id
                    ? 'border-[#00F5D4]/45 bg-[#00F5D4]/12 text-[#F8FAFC]'
                    : 'border-[#1E2433] bg-[#0A0F17] text-[#8892A4] hover:border-[#2A354A]'
                }`}
              >
                  <div className="text-[11px] font-display font-semibold">{mode.label}</div>
                  <div className="mt-0.5 text-[9px] font-mono uppercase tracking-[0.16em] text-[#4A5568]">{mode.desc}</div>
                </button>
              ))}
          </div>

          {!scan && <ScanStage active={scanning} />}

          {error && (
            <div className="rounded-2xl border border-[#FF4D4D]/25 bg-[#FF4D4D]/8 px-4 py-3 text-xs font-mono text-[#FFB3B3]">
              {error}
            </div>
          )}

          {scan && (
            <>
              <div className="grid gap-3 md:grid-cols-3">
                <div className="rounded-3xl border border-[#1E2433] bg-[#0A0F17] p-4">
                  <div className="flex items-center gap-2 text-[10px] font-mono uppercase tracking-[0.18em] text-[#6D7A90]">
                    <HardDrive size={13} />
                    Drive state
                  </div>
                  <div className="mt-3 text-2xl font-display font-bold text-[#F8FAFC]">{scan.drive?.free_human}</div>
                  <div className="mt-1 text-[11px] text-[#6D7A90]">free on {scan.drive?.path}</div>
                </div>
                <div className="rounded-3xl border border-[#1E2433] bg-[#0A0F17] p-4">
                  <div className="flex items-center gap-2 text-[10px] font-mono uppercase tracking-[0.18em] text-[#6D7A90]">
                    <Database size={13} />
                    Found
                  </div>
                  <div className="mt-3 text-2xl font-display font-bold text-[#00F5D4]">{candidates.length}</div>
                  <div className="mt-1 text-[11px] text-[#6D7A90]">cleanup candidates</div>
                </div>
                <div className="rounded-3xl border border-[#1E2433] bg-[#0A0F17] p-4">
                  <div className="flex items-center gap-2 text-[10px] font-mono uppercase tracking-[0.18em] text-[#6D7A90]">
                    <ShieldCheck size={13} />
                    Selected
                  </div>
                  <div className="mt-3 text-2xl font-display font-bold text-[#FFD166]">{formatBytes(selectedBytes)}</div>
                  <div className="mt-1 text-[11px] text-[#6D7A90]">{selectedIds.length} executable item(s)</div>
                </div>
              </div>

              <div className="rounded-3xl border border-[#1E2433] bg-[#0A0F17] p-4">
                <div className="flex items-start gap-3">
                  <div className="rounded-2xl border border-[#00F5D4]/25 bg-[#00F5D4]/10 p-2 text-[#00F5D4]">
                    <Sparkles size={16} />
                  </div>
                  <div className="min-w-0">
                    <div className="text-sm font-display font-semibold text-[#F8FAFC]">{scan.planner?.headline}</div>
                    <p className="mt-2 text-[12px] leading-relaxed text-[#9AA6BA]">{scan.planner?.summary}</p>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-[#1E2433] bg-[#0A0F17] px-4 py-3">
                <div className="text-[11px] font-mono text-[#6D7A90]">
                  Scan took {scan.duration_seconds}s. Best first: <span className="text-[#E8ECF4]">{scan.planner?.best_first}</span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    onClick={() => setSelectedIds(candidates.filter((item) => item.selected_by_default).map((item) => item.id))}
                    className="rounded-xl border border-[#1E2433] bg-[#111824] px-3 py-2 text-[10px] font-mono text-[#8FA0BA] hover:border-[#2A354A]"
                  >
                    Recommended
                  </button>
                  <button
                    onClick={() => setSelectedIds(executableIds)}
                    className="rounded-xl border border-[#1E2433] bg-[#111824] px-3 py-2 text-[10px] font-mono text-[#8FA0BA] hover:border-[#2A354A]"
                  >
                    Select executable
                  </button>
                  <button
                    onClick={() => setSelectedIds([])}
                    className="rounded-xl border border-[#1E2433] bg-[#111824] px-3 py-2 text-[10px] font-mono text-[#8FA0BA] hover:border-[#2A354A]"
                  >
                    Clear
                  </button>
                  <button
                    onClick={handleRun}
                    disabled={running || selectedIds.length === 0}
                    className="inline-flex items-center gap-2 rounded-xl border border-[#00F5D4]/35 bg-[#00F5D4]/12 px-4 py-2 text-[10px] font-mono text-[#B7FFF5] hover:bg-[#00F5D4]/18 disabled:opacity-50"
                  >
                    {running ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
                    Run Selected
                  </button>
                </div>
              </div>

              <div className="grid gap-3">
                {candidates.length === 0 ? (
                  <div className="rounded-2xl border border-[#1E2433] bg-[#0A0F17] px-4 py-6 text-sm text-[#8892A4]">
                    No strong cleanup candidates were found for this drive. That is good news, boring but healthy.
                  </div>
                ) : candidates.map((candidate) => (
                  <CandidateCard
                    key={candidate.id}
                    candidate={candidate}
                    selected={selectedIds.includes(candidate.id)}
                    onToggle={toggleCandidate}
                  />
                ))}
              </div>
            </>
          )}
        </div>

        <div className="space-y-4">
          {scan?.top_areas?.length > 0 && (
            <div className="rounded-3xl border border-[#1E2433] bg-[#0A0F17] p-4">
              <div className="text-[10px] font-mono uppercase tracking-[0.18em] text-[#6D7A90]">Biggest sampled areas</div>
              <div className="mt-3 space-y-2">
                {scan.top_areas.slice(0, 6).map((item) => (
                  <div key={item.path} className="rounded-2xl border border-[#1E2433] bg-[#090D13] px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <div className="truncate text-[11px] font-mono text-[#8FA0BA]">{item.path}</div>
                      <div className="shrink-0 text-[11px] font-mono text-[#E8ECF4]">{item.estimated_human}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {runResult && (
            <div className="rounded-3xl border border-[#06D6A0]/25 bg-[#06D6A0]/8 p-4">
              <div className="flex items-center gap-2 text-sm font-display font-semibold text-[#B7FFF5]">
                <CheckCircle2 size={16} />
                {runResult.message}
              </div>
              <div className="mt-3 space-y-2">
                {(runResult.results || []).map((item) => (
                  <div key={item.id} className="rounded-2xl border border-[#1E2433] bg-[#090D13] px-3 py-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate text-[11px] font-semibold text-[#F8FAFC]">{item.title}</div>
                        <div className="mt-1 text-[10px] leading-relaxed text-[#8892A4]">{item.output}</div>
                      </div>
                      <span className="shrink-0 rounded-full border border-[#1E2433] px-2 py-1 text-[9px] font-mono text-[#8FA0BA]">
                        {item.status}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
