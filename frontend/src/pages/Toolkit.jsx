import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ChevronsUp,
  CheckCircle,
  Download,
  Loader2,
  Package,
  RefreshCw,
  X,
  XCircle,
} from 'lucide-react'
import { getRuntimeVersionOptions, getSystemInfoSection, runAssistantAction } from '../utils/api'
import { useApp } from '../utils/AppContext'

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

export default function Toolkit() {
  const { refreshTick, showNotification } = useApp()
  const [runtimeItems, setRuntimeItems] = useState([])
  const [packageItems, setPackageItems] = useState([])
  const [runtimeLoading, setRuntimeLoading] = useState(false)
  const [packagesLoading, setPackagesLoading] = useState(false)
  const [runtimeError, setRuntimeError] = useState('')
  const [packagesError, setPackagesError] = useState('')
  const [pageLoading, setPageLoading] = useState(false)
  const [installingRuntime, setInstallingRuntime] = useState('')
  const [visibleRuntimeCount, setVisibleRuntimeCount] = useState(0)
  const [expandedRuntimeKey, setExpandedRuntimeKey] = useState('')
  const [runtimeOptionsByKey, setRuntimeOptionsByKey] = useState({})
  const [runtimeOptionsLoading, setRuntimeOptionsLoading] = useState('')
  const [runtimeOptionsError, setRuntimeOptionsError] = useState('')
  const [runtimeDrafts, setRuntimeDrafts] = useState({})
  const requestRef = useRef(0)

  const loadRuntime = useCallback(async (requestId) => {
    setRuntimeLoading(true)
    try {
      const payload = await getSystemInfoSection('runtime')
      if (requestRef.current !== requestId) return
      setRuntimeItems(payload.items || [])
      setRuntimeError('')
    } catch (error) {
      if (requestRef.current !== requestId) return
      setRuntimeError(error.message || 'Unable to load runtimes')
      setRuntimeItems([])
    } finally {
      if (requestRef.current === requestId) {
        setRuntimeLoading(false)
      }
    }
  }, [])

  const loadPackages = useCallback(async (requestId) => {
    setPackagesLoading(true)
    try {
      const payload = await getSystemInfoSection('npm-packages')
      if (requestRef.current !== requestId) return
      const items = payload.items || []
      if (items.length === 0) {
        throw new Error('No package manifests were found for this running build.')
      }
      setPackageItems(items)
      setPackagesError('')
    } catch (error) {
      if (requestRef.current !== requestId) return
      setPackagesError(error.message || 'Unable to load packages')
      setPackageItems([])
    } finally {
      if (requestRef.current === requestId) {
        setPackagesLoading(false)
      }
    }
  }, [])

  const refresh = useCallback(async () => {
    const requestId = Date.now()
    requestRef.current = requestId
    setPageLoading(true)
    setVisibleRuntimeCount(0)
    await Promise.allSettled([
      loadRuntime(requestId),
      loadPackages(requestId),
    ])
    if (requestRef.current === requestId) {
      setPageLoading(false)
    }
  }, [loadPackages, loadRuntime])

  useEffect(() => {
    void refresh()
  }, [refresh, refreshTick])

  useEffect(() => {
    setVisibleRuntimeCount(0)
    if (!runtimeItems.length) return undefined

    let cancelled = false
    const timers = runtimeItems.map((_, index) => window.setTimeout(() => {
      if (!cancelled) {
        setVisibleRuntimeCount((current) => Math.max(current, index + 1))
      }
    }, 110 * (index + 1)))

    return () => {
      cancelled = true
      timers.forEach((timerId) => window.clearTimeout(timerId))
    }
  }, [runtimeItems])

  const expandedRuntime = useMemo(
    () => runtimeItems.find((runtime) => runtime.key === expandedRuntimeKey) || null,
    [expandedRuntimeKey, runtimeItems],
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
        void loadRuntime(currentRequest)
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
        void loadRuntime(currentRequest)
      }, result.status === 'admin_requested' ? 6000 : 2500)
    } catch (error) {
      showNotification(error.message || `Could not start ${runtime.name} update.`, 'error')
    } finally {
      setInstallingRuntime('')
    }
  }

  const visibleRuntimeItems = runtimeItems.slice(0, visibleRuntimeCount)
  const runtimeSkeletonCount = runtimeLoading && runtimeItems.length === 0
    ? 8
    : Math.max(0, runtimeItems.length - visibleRuntimeItems.length)

  return (
    <div className="w-full space-y-5 animate-fade-in">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <div className="text-[10px] font-mono text-[#00F5D4]">TOOLKIT</div>
          <div className="mt-1 text-xs text-[#6D7A90]">Manage runtimes, SDK-style dependencies, and key project packages.</div>
        </div>
        <button
          onClick={refresh}
          className="flex items-center gap-1.5 text-[10px] font-mono text-[#4A5568] hover:text-[#8892A4] transition-colors"
        >
          <RefreshCw size={11} className={pageLoading ? 'animate-spin' : ''} />
          Refresh
        </button>
      </div>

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
          {runtimeError && !runtimeItems.length && (
            <div className="px-4 py-3 text-xs font-mono text-[#FF4D4D] border-t border-[#1E2433]">{runtimeError}</div>
          )}
        </div>
      </div>

      <div>
        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">KEY PACKAGES</div>
        <div className="card overflow-hidden">
          {packageItems.length > 0 ? (
            packageItems.map((pkg, index) => (
              <div key={pkg.name} className={`flex items-center justify-between px-4 py-2.5 ${index < packageItems.length - 1 ? 'border-b border-[#1E2433]' : ''}`}>
                <div className="flex items-center gap-2">
                  <Package size={11} className="text-[#3B82F6]" />
                  <span className="text-xs font-mono text-[#E8ECF4]">{pkg.name}</span>
                </div>
                <span className="text-[10px] font-mono text-[#4A5568]">v{pkg.version}</span>
              </div>
            ))
          ) : packagesError ? (
            <div className="px-4 py-3 text-xs font-mono text-[#FF4D4D]">{packagesError}</div>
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
