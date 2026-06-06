import React, { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle,
  Cpu,
  Download,
  ExternalLink,
  Gamepad2,
  Gauge,
  Loader2,
  PackageCheck,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Wrench,
} from 'lucide-react'
import { getSystemInfoSection, runAssistantAction } from '../utils/api'
import { useApp } from '../utils/AppContext'

const SCAN_STEPS = [
  { key: 'drivers', label: 'Drivers', icon: Cpu, accent: '#AAB4C5' },
  { key: 'runtimes', label: 'VC++ / runtimes', icon: PackageCheck, accent: '#00F5D4' },
  { key: 'directx', label: 'DirectX / game libs', icon: Gamepad2, accent: '#4F8CFF' },
  { key: 'performance', label: 'Performance', icon: Gauge, accent: '#FFD166' },
]

function DriverBoosterMark({ className = '' }) {
  return (
    <svg viewBox="0 0 64 64" className={className} fill="none" aria-hidden="true">
      <circle cx="32" cy="32" r="29" fill="#11151D" stroke="currentColor" strokeWidth="4" />
      <path d="M34 13h15v15" stroke="currentColor" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M48 15 34.5 28.5" stroke="currentColor" strokeWidth="6" strokeLinecap="round" />
      <path d="M31 20a12 12 0 1 0 12 12" stroke="currentColor" strokeWidth="6" strokeLinecap="round" />
      <path d="M32 32h.01" stroke="currentColor" strokeWidth="7" strokeLinecap="round" />
    </svg>
  )
}

function statusTone(item) {
  return item?.problem || item?.status === 'missing' || item?.severity === 'warning'
    ? {
        label: item?.status === 'missing' ? 'missing' : 'needs attention',
        icon: AlertTriangle,
        badge: 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FFB3B3]',
      }
    : {
        label: 'healthy',
        icon: CheckCircle,
        badge: 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]',
      }
}

function openResource(resource) {
  const url = String(resource?.url || '').trim()
  if (!url) return
  if (url.startsWith('http://') || url.startsWith('https://')) {
    window.open(url, '_blank', 'noopener,noreferrer')
    return
  }
  window.location.href = url
}

function normalizeResource(resource) {
  if (resource && typeof resource === 'object') return resource
  const text = String(resource || '')
  if (text.includes('ms-settings:windowsupdate')) {
    return { label: 'Windows Update', url: 'ms-settings:windowsupdate', kind: 'system' }
  }
  const urlMatch = text.match(/url=([^;}\s]+)/i)
  const labelMatch = text.match(/label=([^;}]+)/i)
  return {
    label: labelMatch?.[1]?.trim() || 'Open resource',
    url: urlMatch?.[1]?.trim() || '',
    kind: 'resource',
  }
}

function normalizeActionParams(params) {
  return params && typeof params === 'object' && !Array.isArray(params) ? params : {}
}

function buildDriverFindings(driverData) {
  return (driverData?.devices || []).map((device, index) => ({
    id: `driver:${device.hardware_id || device.device_name || index}`,
    type: 'driver',
    title: device.device_name || 'Unknown device',
    subtitle: `${device.pnp_class || 'device'} | ${device.status || 'unknown'}`,
    status: device.problem ? 'warning' : 'ok',
    problem: Boolean(device.problem),
    severity: device.problem ? 'warning' : 'ok',
    detail: [
      device.manufacturer ? `Manufacturer: ${device.manufacturer}` : '',
      device.service ? `Service: ${device.service}` : '',
      device.hardware_id || '',
    ].filter(Boolean).join(' | '),
    action: null,
    resources: (device.resources || []).map(normalizeResource).filter((resource) => resource.url),
  }))
}

function buildGameDependencyFindings(runtimeData) {
  const runtimes = runtimeData?.items || []
  const runtimeMap = new Map(runtimes.map((item) => [String(item.key || '').toLowerCase(), item]))
  const runtimeFamilies = [
    {
      id: 'game:directx-june-2010',
      key: 'directx',
      title: 'DirectX End-User Runtimes',
      subtitle: 'legacy game component',
      detail: 'Older games and mods often need legacy DirectX side-by-side files even when modern DirectX is installed.',
      resources: [{ label: 'Microsoft DirectX Runtime', url: 'https://www.microsoft.com/en-us/download/details.aspx?id=8109', kind: 'official' }],
    },
    {
      id: 'game:vcredist-x86',
      key: 'vcredist-x86',
      title: 'Visual C++ Redistributable (x86)',
      subtitle: 'game/app runtime pack',
      detail: 'A lot of games still need 32-bit VC++ families even on 64-bit Windows.',
      resources: [{ label: 'Microsoft VC++ Redistributable', url: 'https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist', kind: 'official' }],
    },
    {
      id: 'game:vcredist-x64',
      key: 'vcredist-x64',
      title: 'Visual C++ Redistributable (x64)',
      subtitle: 'game/app runtime pack',
      detail: 'Modern games, launchers, and helper tools usually need the current 64-bit VC++ runtime family.',
      resources: [{ label: 'Microsoft VC++ Redistributable', url: 'https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist', kind: 'official' }],
    },
    {
      id: 'game:openal',
      key: 'openal',
      title: 'OpenAL',
      subtitle: 'legacy audio component',
      detail: 'Some older games still rely on OpenAL for audio initialization and effects.',
      resources: [{ label: 'OpenAL installer', url: 'https://www.openal.org/downloads/', kind: 'official' }],
    },
    {
      id: 'game:dotnet',
      key: 'dotnet-desktop',
      title: '.NET Desktop Runtime',
      subtitle: 'launcher and helper dependency',
      detail: 'Game launchers and support apps often depend on a recent .NET Desktop Runtime.',
      resources: [{ label: '.NET downloads', url: 'https://dotnet.microsoft.com/en-us/download/dotnet', kind: 'official' }],
    },
  ]

  return runtimeFamilies.map((family) => {
    const runtime = runtimeMap.get(family.key)
    const healthy = runtime?.status === 'ok'
    return {
      id: family.id,
      type: 'component',
      title: family.title,
      subtitle: healthy ? `${family.subtitle} | installed` : `${family.subtitle} | review recommended`,
      status: healthy ? 'ok' : 'missing',
      severity: healthy ? 'ok' : 'warning',
      problem: !healthy,
      detail: healthy
        ? `${family.detail} Current state looks usable, but you can still reinstall it from the official source if a game specifically asks for it.`
        : family.detail,
      action: runtime?.update_action || runtime?.install_action || null,
      resources: family.resources,
    }
  })
}

function ScanLane({ step, active, done, index }) {
  const Icon = step.icon
  return (
    <div className={`relative overflow-hidden rounded-2xl border px-4 py-3 transition-all ${
      active
        ? 'border-[#00F5D4]/35 bg-[#00F5D4]/10 shadow-[0_0_34px_rgba(0,245,212,0.08)]'
        : done
          ? 'border-[#06D6A0]/20 bg-[#06D6A0]/8'
          : 'border-[#1E2433] bg-[#0B1017]'
    }`}
    >
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#1E2433] bg-[#10141D]" style={{ color: step.accent }}>
          <Icon size={17} className={active ? 'animate-pulse' : ''} />
        </div>
        <div className="min-w-0">
          <div className="text-sm font-display font-semibold text-[#E8ECF4]">{step.label}</div>
          <div className="mt-1 text-[10px] font-mono text-[#4A5568]">
            {done ? 'completed' : active ? 'scanning now' : `queued ${index + 1}`}
          </div>
        </div>
      </div>
      {active && <div className="driver-scan-sweep" />}
    </div>
  )
}

export default function DriverBooster() {
  const { showNotification } = useApp()
  const [driverData, setDriverData] = useState(null)
  const [runtimeData, setRuntimeData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [scanStep, setScanStep] = useState(0)
  const [error, setError] = useState('')
  const [runningActionId, setRunningActionId] = useState('')
  const [selectedIds, setSelectedIds] = useState([])
  const [createRestorePoint, setCreateRestorePoint] = useState(true)

  async function refresh() {
    setLoading(true)
    setError('')
    setSelectedIds([])
    setScanStep(0)

    try {
      const stepTimer = window.setInterval(() => {
        setScanStep((value) => Math.min(SCAN_STEPS.length - 1, value + 1))
      }, 520)

      const [drivers, runtimes] = await Promise.all([
        getSystemInfoSection('driver-health'),
        getSystemInfoSection('runtime'),
      ])
      window.clearInterval(stepTimer)
      setScanStep(SCAN_STEPS.length)
      setDriverData(drivers)
      setRuntimeData(runtimes)
    } catch (err) {
      setError(err.message || 'Unable to complete the driver and runtime scan right now.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  const findings = useMemo(() => {
    const combined = [
      ...buildDriverFindings(driverData),
      ...buildGameDependencyFindings(runtimeData),
    ]
    return combined.sort((a, b) => Number(b.problem) - Number(a.problem))
  }, [driverData, runtimeData])

  const selectedFindings = findings.filter((item) => selectedIds.includes(item.id))
  const issueCount = findings.filter((item) => item.problem).length
  const allSelected = findings.length > 0 && selectedIds.length === findings.length

  function toggleFinding(id) {
    setSelectedIds((prev) => (
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    ))
  }

  function toggleSelectAll() {
    setSelectedIds(allSelected ? [] : findings.map((item) => item.id))
  }

  async function runAction(action) {
    if (!action?.id) return
    setRunningActionId(action.id)
    try {
      const result = await runAssistantAction('driver_booster', action.id, {
        approved: true,
        asAdmin: Boolean(action.requires_admin),
        params: {
          ...normalizeActionParams(action.params),
          create_restore_point: createRestorePoint,
        },
      })
      showNotification(result.output || `${action.label} started.`, result.status === 'failed' ? 'error' : 'success')
    } catch (err) {
      showNotification(err.message || `Could not start ${action.label}.`, 'error')
    } finally {
      setRunningActionId('')
    }
  }

  async function runSelected() {
    const runnable = selectedFindings.filter((item) => item.action)
    if (runnable.length === 0) {
      showNotification('Selected items only have manual official links right now. Open their vendor buttons to continue.', 'error')
      return
    }

    for (const item of runnable) {
      await runAction(item.action)
    }
  }

  return (
    <div className="space-y-5 animate-fade-in">
      <div className="driver-booster-hero">
        <div className="relative z-10 flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex items-start gap-4">
            <div className="driver-booster-orb text-[#9CA3AF]">
              <DriverBoosterMark className="h-14 w-14" />
            </div>
            <div>
              <div className="text-[10px] font-mono tracking-[0.28em] text-[#00F5D4]">// DRIVER BOOSTER</div>
              <div className="mt-1 text-2xl font-display font-bold text-[#E8ECF4]">Scan drivers, runtimes, game libs, and performance signals</div>
              <div className="mt-2 max-w-3xl text-sm leading-relaxed text-[#AAB4C5]">
                Select the findings you want to fix, create a restore point first, then use official Windows/vendor paths or runtime installers.
              </div>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={refresh}
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-xl border border-[#00F5D4]/25 bg-[#00F5D4]/10 px-4 py-2 text-[11px] font-mono text-[#B7FFF5] hover:bg-[#00F5D4]/15 disabled:opacity-50"
            >
              <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
              Scan Again
            </button>
            <button
              type="button"
              onClick={runSelected}
              disabled={selectedFindings.length === 0 || Boolean(runningActionId)}
              className="inline-flex items-center gap-2 rounded-xl border border-[#4F8CFF]/30 bg-[#4F8CFF]/10 px-4 py-2 text-[11px] font-mono text-[#B6D3FF] hover:bg-[#4F8CFF]/15 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {runningActionId ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}
              Update Selected
            </button>
          </div>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-4">
        {SCAN_STEPS.map((step, index) => (
          <ScanLane
            key={step.key}
            step={step}
            index={index}
            active={loading && scanStep === index}
            done={!loading || scanStep > index}
          />
        ))}
      </div>

      {error && (
        <div className="card px-4 py-3 text-xs font-mono text-[#FF4D4D] border-[#FF4D4D]/20">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.35fr_0.65fr]">
        <div className="card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1E2433] px-4 py-4">
            <div>
              <div className="text-sm font-display font-semibold text-[#E8ECF4]">Scan Findings</div>
              <div className="mt-1 text-[11px] text-[#6D7A90]">{issueCount} items need review | {selectedFindings.length} selected</div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setCreateRestorePoint((value) => !value)}
                className={`inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-[11px] font-mono ${
                  createRestorePoint
                    ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                    : 'border-[#1E2433] bg-[#121722] text-[#8892A4]'
                }`}
              >
                <RotateCcw size={12} />
                Restore Point
              </button>
              <button
                type="button"
                onClick={toggleSelectAll}
                className="rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#AAB4C5] hover:border-[#2A3244] hover:text-[#E8ECF4]"
              >
                {allSelected ? 'Clear Selection' : 'Select All'}
              </button>
            </div>
          </div>

          {loading && !driverData ? (
            <div className="space-y-3 p-4">
              {[0, 1, 2, 3].map((item) => (
                <div key={item} className="rounded-2xl border border-[#1E2433] bg-[#0B1017] p-4 animate-pulse">
                  <div className="h-4 w-56 rounded bg-[#121826]" />
                  <div className="mt-3 h-3 w-4/5 rounded bg-[#121826]" />
                </div>
              ))}
            </div>
          ) : findings.length === 0 ? (
            <div className="px-4 py-10 text-center text-sm text-[#6D7A90]">No scan findings are available yet.</div>
          ) : (
            <div className="divide-y divide-[#1E2433]">
              {findings.map((item) => {
                const tone = statusTone(item)
                const Icon = tone.icon
                const selected = selectedIds.includes(item.id)
                return (
                  <div key={item.id} className={`p-4 transition-colors ${selected ? 'bg-[#122033]/55' : 'hover:bg-[#10141D]'}`}>
                    <div className="flex items-start gap-3">
                      <input
                        type="checkbox"
                        checked={selected}
                        onChange={() => toggleFinding(item.id)}
                        className="mt-1 h-4 w-4 accent-[#4F8CFF]"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="text-sm font-display font-semibold text-[#E8ECF4] break-words">{item.title}</div>
                            <div className="mt-1 text-[10px] font-mono text-[#4A5568]">{item.type} | {item.subtitle}</div>
                          </div>
                          <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-mono ${tone.badge}`}>
                            <Icon size={11} />
                            {tone.label}
                          </span>
                        </div>

                        <div className="mt-3 text-[11px] leading-relaxed text-[#AAB4C5] break-words">{item.detail}</div>

                        <div className="mt-3 flex flex-wrap gap-2">
                          {item.action && (
                            <button
                              type="button"
                              onClick={() => runAction(item.action)}
                              disabled={Boolean(runningActionId)}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-[#4F8CFF]/30 bg-[#4F8CFF]/10 px-2.5 py-1.5 text-[10px] font-mono text-[#B6D3FF] hover:bg-[#4F8CFF]/15 disabled:opacity-50"
                            >
                              {runningActionId === item.action.id ? <Loader2 size={11} className="animate-spin" /> : <Wrench size={11} />}
                              {item.action.label}
                            </button>
                          )}
                          {item.resources.map((resource, resourceIndex) => (
                            <button
                              key={`${item.id}-${resource.url}-${resourceIndex}`}
                              type="button"
                              onClick={() => openResource(resource)}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-[#1E2433] bg-[#05070A] px-2.5 py-1.5 text-[10px] font-mono text-[#AAB4C5] hover:border-[#38BDF8]/30 hover:text-[#E8ECF4]"
                            >
                              <ExternalLink size={11} />
                              {resource.label}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        <div className="space-y-4">
          <div className="card p-4">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#06D6A0]/25 bg-[#06D6A0]/10 text-[#06D6A0]">
                <ShieldCheck size={17} />
              </div>
              <div>
                <div className="text-sm font-display font-semibold text-[#E8ECF4]">Protection</div>
                <div className="mt-1 text-[11px] text-[#6D7A90]">
                  {createRestorePoint ? 'Restore point requested before risky updates.' : 'Restore point disabled for this run.'}
                </div>
              </div>
            </div>
          </div>

          <div className="card p-4">
            <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#FFD166]">
              <Sparkles size={12} /> SUMMARY
            </div>
            <div className="mt-4 grid grid-cols-2 gap-3">
              <div className="rounded-2xl border border-[#1E2433] bg-[#0B1017] p-3">
                <div className="text-2xl font-display font-bold text-[#E8ECF4]">{findings.length}</div>
                <div className="mt-1 text-[10px] font-mono text-[#4A5568]">total checks</div>
              </div>
              <div className="rounded-2xl border border-[#1E2433] bg-[#0B1017] p-3">
                <div className="text-2xl font-display font-bold text-[#FFB3B3]">{issueCount}</div>
                <div className="mt-1 text-[10px] font-mono text-[#4A5568]">review items</div>
              </div>
            </div>
            <div className="mt-4 text-[11px] leading-relaxed text-[#8892A4]">
              Real driver installation still goes through Windows Update or vendor installers. That is slower than “one magic button,” but it is much safer and easier to roll back.
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
