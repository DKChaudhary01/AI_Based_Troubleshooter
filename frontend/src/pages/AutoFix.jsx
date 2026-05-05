import React, { useEffect, useRef, useState } from 'react'
import { Wrench, CheckCircle2, Play, AlertTriangle, Loader2, ExternalLink, FolderOpen } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import SeverityBadge from '../components/SeverityBadge'
import { useApp } from '../utils/AppContext'
import {
  applyFix,
  createGuidedFixSnapshot,
  getDownloadAutomationPolicy,
  getFixPlan,
  openRemoteDllBrowser,
  restoreGuidedFixSnapshot,
  runInstantDllAutofix,
  runAssistantAction,
  runLocalDllRepair,
  runRemoteDllRepair,
  setDownloadAutomationPolicy,
  verifyGuidedFixTarget,
} from '../utils/api'

const RISK_COLOR = { none: '#06D6A0', low: '#3B82F6', medium: '#FFD166', high: '#FF4D4D' }
const STATUS_STYLES = {
  completed: { label: 'completed', className: 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#06D6A0]' },
  partial: { label: 'partial', className: 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFD166]' },
  opened: { label: 'opened', className: 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#06D6A0]' },
  awaiting_approval: { label: 'ready', className: 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFD166]' },
  admin_requested: { label: 'admin requested', className: 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFD166]' },
  failed: { label: 'failed', className: 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FF4D4D]' },
  blocked: { label: 'blocked', className: 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FF4D4D]' },
  pending: { label: 'pending', className: 'border-[#2A3244] bg-[#11161F] text-[#8892A4]' },
}
const DLL_REPAIR_PATTERN = /\b(?:\.dll|entry point|dynamic link library|mss32|miles sound)\b/i
const DLL_NAME_PATTERN = /\b([A-Za-z0-9_.-]+\.dll)\b/i
const DEFAULT_MSS32_CANDIDATE_PATHS = [
  'C:\\Users\\dkcha\\Downloads\\mss32.zip',
  'C:\\Users\\dkcha\\Downloads\\mss32 (1).zip',
  'C:\\Users\\dkcha\\Downloads\\mss32 (2).zip',
]

function SkeletonBlock({ className = '' }) {
  return <div className={`animate-pulse rounded bg-[#121826] ${className}`.trim()} />
}

function GuidedStepSkeleton() {
  return (
    <div className="border-b border-[#1E2433] last:border-0 px-4 py-4 space-y-3 animate-pulse">
      <div className="flex items-start gap-3">
        <div className="w-6 h-6 rounded-full bg-[#121826] border border-[#1E2433] mt-0.5" />
        <div className="flex-1 min-w-0 space-y-2">
          <div className="flex items-center gap-2">
            <SkeletonBlock className="h-4 w-40" />
            <SkeletonBlock className="h-4 w-16" />
          </div>
          <SkeletonBlock className="h-3 w-11/12" />
          <SkeletonBlock className="h-2.5 w-20" />
        </div>
      </div>
    </div>
  )
}

function isPackagedDesktopApp() {
  return typeof window !== 'undefined' && ('__TAURI__' in window || '__TAURI_INTERNALS__' in window || '__TAURI_IPC__' in window)
}

async function getTauriDialogApi() {
  return import('@tauri-apps/api/dialog')
}

function statusMeta(status) {
  return STATUS_STYLES[status] || STATUS_STYLES.pending
}

function isRunnable(step) {
  return Boolean(step?.actionId)
}

function looksLikeDllRepairCase(analysis) {
  const haystack = `${analysis?.errorMessage || ''}\n${analysis?.explanation || ''}\n${analysis?.fix || ''}`
  return DLL_REPAIR_PATTERN.test(haystack)
}

function extractLikelyDllName(analysis) {
  const haystack = `${analysis?.errorMessage || ''}\n${analysis?.explanation || ''}\n${analysis?.fix || ''}`
  const match = haystack.match(DLL_NAME_PATTERN)
  if (match?.[1]) {
    return match[1].toLowerCase()
  }
  if (/\bmss32|miles sound|gta myriad|myriad island\b/i.test(haystack)) {
    return 'mss32.dll'
  }
  return ''
}

function hostnameForUrl(value) {
  try {
    return new URL(String(value || '').trim()).hostname.toLowerCase()
  } catch {
    return ''
  }
}

function scoreRemoteSource(resource) {
  const url = String(resource?.url || '').toLowerCase()
  let score = 0
  if (url.includes('/search/')) score -= 30
  if (url.endsWith('.dll.html')) score += 40
  if (resource?.trusted) score += 20
  if (resource?.kind === 'official') score += 10
  return score
}

function isDllRemoteAutomationSource(resource, analysis) {
  if (!looksLikeDllRepairCase(analysis)) return false
  const url = String(resource?.url || '').toLowerCase()
  const host = String(resource?.host || '').toLowerCase()
  const kind = String(resource?.kind || '').toLowerCase()

  return (
    kind === 'manual'
    || host.endsWith('dll-files.com')
    || url.endsWith('.dll.html')
    || url.includes('/search/?q=')
  )
}

function isMeaningfulVerificationAction(action) {
  const kind = String(action?.kind || '').toLowerCase()
  return Boolean(kind) && !['url', 'uri'].includes(kind)
}

function countResolvedActionSteps(stepList = []) {
  return stepList.filter((item) => item?.actionId && !['pending', 'awaiting_approval'].includes(String(item?.status || '').toLowerCase())).length
}

function countPendingActionSteps(stepList = []) {
  return stepList.filter((item) => item?.actionId && ['pending', 'awaiting_approval'].includes(String(item?.status || '').toLowerCase())).length
}

function hasExecutedVerifiableAction(stepList = []) {
  return stepList.some((item) => (
    item?.actionId
    && ['completed', 'opened'].includes(String(item?.status || '').toLowerCase())
    && isMeaningfulVerificationAction(item?.action)
  ))
}

function verificationTone(status) {
  if (status === 'verified_fixed') return 'success'
  if (status === 'manual_verification_required') return 'success'
  return 'error'
}

function verificationMessage(status) {
  if (status === 'verified_fixed') return 'Auto verification says the target stayed up cleanly.'
  if (status === 'manual_verification_required') return 'Windows wants elevation before auto verification can finish this launch.'
  if (status === 'same_error_detected') return 'Auto verification still saw the same error family.'
  if (status === 'launch_changed') return 'Auto verification saw a different launch outcome after the fix.'
  if (status === 'launch_failed') return 'Auto verification saw the target exit before it stayed stable.'
  return 'Auto verification could not confirm the repair yet.'
}

export default function AutoFix() {
  const location = useLocation()
  const navigate = useNavigate()
  const { currentAnalysis, setCurrentAnalysis, showNotification, checkBackend } = useApp()
  const [steps, setSteps] = useState([])
  const [loadingPlan, setLoadingPlan] = useState(false)
  const [applying, setApplying] = useState(false)
  const [issueSignature, setIssueSignature] = useState('general_support')
  const [runSummary, setRunSummary] = useState(null)
  const [runningStepId, setRunningStepId] = useState(null)
  const [dllRepairBusy, setDllRepairBusy] = useState(false)
  const [dllRepairResult, setDllRepairResult] = useState(null)
  const [instantDllBusy, setInstantDllBusy] = useState(false)
  const [downloadPolicy, setDownloadPolicyState] = useState({
    allow_remote_downloads: false,
    trusted_domains: [],
    max_version_attempts: 5,
  })
  const [policyLoading, setPolicyLoading] = useState(false)
  const [remoteRepairBusy, setRemoteRepairBusy] = useState('')
  const [remoteRepairResult, setRemoteRepairResult] = useState(null)
  const [remoteBrowserBusy, setRemoteBrowserBusy] = useState('')
  const [remoteBrowserResult, setRemoteBrowserResult] = useState(null)
  const [snapshotBusy, setSnapshotBusy] = useState(false)
  const [snapshotResult, setSnapshotResult] = useState(null)
  const [rollbackBusy, setRollbackBusy] = useState(false)
  const [verificationBusy, setVerificationBusy] = useState(false)
  const [verificationResult, setVerificationResult] = useState(null)
  const autoRunRequestRef = useRef('')
  const targetExecutablePath = String(currentAnalysis?.targetExecutablePath || '').trim()
  const canTryLocalDllRepair = Boolean(targetExecutablePath && looksLikeDllRepairCase(currentAnalysis))
  const likelyDllName = extractLikelyDllName(currentAnalysis)
  const remoteSourceSeed = [...(currentAnalysis?.resources || [])]
  if (looksLikeDllRepairCase(currentAnalysis) && likelyDllName) {
    const hasDetailPage = remoteSourceSeed.some((resource) => String(resource?.url || '').toLowerCase().endsWith(`/${likelyDllName.replace('.dll', '').toLowerCase()}.dll.html`))
    const hasSearchPage = remoteSourceSeed.some((resource) => String(resource?.url || '').toLowerCase().includes(`/search/?q=${likelyDllName.toLowerCase()}`))
    if (!hasDetailPage) {
      remoteSourceSeed.unshift({
        label: `DLL-files page for ${likelyDllName}`,
        url: `https://www.dll-files.com/${likelyDllName.toLowerCase()}.html`,
        kind: 'manual',
      })
    }
    if (!hasSearchPage) {
      remoteSourceSeed.push({
        label: `DLL-files search for ${likelyDllName}`,
        url: `https://www.dll-files.com/search/?q=${likelyDllName.toLowerCase()}`,
        kind: 'manual',
      })
    }
  }

  const remoteSources = remoteSourceSeed.map((resource, index) => {
    const url = String(resource?.url || '').trim()
    const host = hostnameForUrl(url)
    const trusted = Boolean(
      host
      && (downloadPolicy.trusted_domains || []).some((allowed) => host === allowed || host.endsWith(`.${allowed}`))
    )
    return {
      id: `${host || 'resource'}-${index}`,
      url,
      host,
      label: String(resource?.label || 'Remote source').trim(),
      kind: String(resource?.kind || 'reference').trim(),
      trusted,
    }
  }).filter((resource) => resource.url)
    .filter((resource) => isDllRemoteAutomationSource(resource, currentAnalysis))
    .sort((left, right) => scoreRemoteSource(right) - scoreRemoteSource(left))

  useEffect(() => {
    let cancelled = false

    async function loadPlan() {
      if (!currentAnalysis) return
      setLoadingPlan(true)
      setRunSummary(null)
      setDllRepairResult(null)

      try {
        const plan = await getFixPlan(currentAnalysis)
        if (!cancelled) {
          setSteps(plan.steps || [])
          setIssueSignature(plan.issueSignature || 'general_support')
        }
      } catch {
        if (!cancelled) {
          setSteps([])
        }
      } finally {
        if (!cancelled) {
          setLoadingPlan(false)
        }
      }
    }

    loadPlan()
    return () => {
      cancelled = true
    }
  }, [currentAnalysis])

  useEffect(() => {
    setSnapshotResult(null)
    setVerificationResult(null)
  }, [currentAnalysis?.id, currentAnalysis?.timestamp, targetExecutablePath])

  useEffect(() => {
    let cancelled = false

    async function loadPolicy() {
      setPolicyLoading(true)
      try {
        const policy = await getDownloadAutomationPolicy()
        if (!cancelled) {
          setDownloadPolicyState(policy)
        }
      } catch {
        if (!cancelled) {
          setDownloadPolicyState({
            allow_remote_downloads: false,
            trusted_domains: [],
            max_version_attempts: 5,
          })
        }
      } finally {
        if (!cancelled) {
          setPolicyLoading(false)
        }
      }
    }

    loadPolicy()
    return () => {
      cancelled = true
    }
  }, [])

  async function chooseExecutable() {
    if (!isPackagedDesktopApp()) {
      showNotification('Executable selection is available in the packaged desktop app.', 'error')
      return
    }

    try {
      const { open } = await getTauriDialogApi()
      const selected = await open({
        multiple: false,
        directory: false,
        filters: [{ name: 'Programs', extensions: ['exe'] }],
      })

      if (typeof selected === 'string' && selected.trim()) {
        setCurrentAnalysis({
          ...currentAnalysis,
          targetExecutablePath: selected.trim(),
        })
        showNotification('Target executable selected for Guided Fix.')
      }
    } catch (error) {
      showNotification(error.message || 'Could not open the executable picker.', 'error')
    }
  }

  async function handleCreateSnapshot({ silent = false } = {}) {
    if (!targetExecutablePath) {
      if (!silent) {
        showNotification('Choose the target EXE first so Guided Fix can create a rollback snapshot.', 'error')
      }
      return null
    }

    setSnapshotBusy(true)
    try {
      const result = await createGuidedFixSnapshot({
        label: currentAnalysis?.errorMessage || currentAnalysis?.language || 'Scoped repair snapshot',
        issueText: currentAnalysis?.errorMessage || '',
        issueExplanation: currentAnalysis?.explanation || '',
        exePath: targetExecutablePath,
      })
      setSnapshotResult(result)
      if (!silent) {
        showNotification(result.summary || 'Safety snapshot created.')
      }
      return result
    } catch (error) {
      if (!silent) {
        showNotification(error.message || 'Could not create the rollback snapshot.', 'error')
      }
      return null
    } finally {
      setSnapshotBusy(false)
    }
  }

  async function ensureSnapshotAvailable() {
    if (!targetExecutablePath) return null
    if (snapshotResult?.snapshot_id && snapshotResult?.exe_path === targetExecutablePath) {
      return snapshotResult
    }
    return handleCreateSnapshot({ silent: true })
  }

  async function handleRestoreSnapshot() {
    if (!snapshotResult?.snapshot_id && !snapshotResult?.snapshot_path) {
      showNotification('Create a safety snapshot first so Guided Fix has something to roll back to.', 'error')
      return
    }

    setRollbackBusy(true)
    try {
      const result = await restoreGuidedFixSnapshot({
        snapshotId: snapshotResult?.snapshot_id || '',
        snapshotPath: snapshotResult?.snapshot_path || '',
      })
      showNotification(result.summary || 'Rollback completed.', 'success')
      await checkBackend()
    } catch (error) {
      showNotification(error.message || 'Could not restore the repair snapshot.', 'error')
    } finally {
      setRollbackBusy(false)
    }
  }

  function shouldAutoVerifyAfterGuidedRun(stepList = []) {
    if (!targetExecutablePath) return false
    if (looksLikeDllRepairCase(currentAnalysis)) return false
    if (!Array.isArray(stepList) || stepList.length === 0) return false
    if (countPendingActionSteps(stepList) > 0) return false
    return hasExecutedVerifiableAction(stepList)
  }

  async function runVerification({ silent = false } = {}) {
    if (!targetExecutablePath) {
      if (!silent) {
        showNotification('Choose the target EXE first so Guided Fix can verify the launch.', 'error')
      }
      return null
    }

    setVerificationBusy(true)
    try {
      const result = await verifyGuidedFixTarget({
        exePath: targetExecutablePath,
        issueText: currentAnalysis?.errorMessage || '',
        issueExplanation: currentAnalysis?.explanation || '',
      })
      setVerificationResult(result)
      if (!silent) {
        showNotification(verificationMessage(result.status), verificationTone(result.status))
      }
      await checkBackend()
      return result
    } catch (error) {
      if (!silent) {
        showNotification(error.message || 'Could not verify the target launch.', 'error')
      }
      return {
        status: 'verification_failed',
        summary: error.message || 'Could not verify the target launch.',
      }
    } finally {
      setVerificationBusy(false)
    }
  }

  async function handleVerifyTarget() {
    await runVerification({ silent: false })
  }

  async function handleApplyFix() {
    setApplying(true)
    setRunSummary(null)

    try {
      const snapshot = targetExecutablePath ? await ensureSnapshotAvailable() : null
      if (targetExecutablePath) {
        setSnapshotResult((current) => current || snapshot)
      }
      const result = await applyFix(currentAnalysis)
      const nextSteps = result.steps || []
      let autoVerification = null
      if (shouldAutoVerifyAfterGuidedRun(nextSteps)) {
        autoVerification = await runVerification({ silent: true })
      }
      setSteps(result.steps || [])
      setIssueSignature(result.issueSignature || 'general_support')
      setRunSummary({
        status: autoVerification && autoVerification.status !== 'verified_fixed'
          ? (autoVerification.status === 'manual_verification_required' ? 'admin_requested' : 'partial')
          : result.status,
        executedSteps: result.executedSteps || 0,
        pendingSteps: result.pendingSteps || 0,
        durationSeconds: result.durationSeconds || 0,
        snapshotReady: Boolean(snapshot),
        autoVerified: Boolean(autoVerification),
        verificationStatus: autoVerification?.status || '',
        verificationSummary: autoVerification?.summary || '',
      })
      if (autoVerification) {
        showNotification(
          `Guided Fix ran ${result.executedSteps || 0} safe step${result.executedSteps === 1 ? '' : 's'} and then auto-verified the target app. ${verificationMessage(autoVerification.status)}`,
          verificationTone(autoVerification.status),
        )
      } else if ((result.executedSteps || 0) > 0) {
        showNotification(`Guided Fix ran ${result.executedSteps} safe step${result.executedSteps === 1 ? '' : 's'} automatically.`)
      } else if ((result.pendingSteps || 0) > 0) {
        showNotification('Guided Fix prepared the plan. The remaining steps are ready for your click.')
      } else {
        showNotification('Guided Fix refreshed the plan for this issue.')
      }
      await checkBackend()
    } catch (error) {
      showNotification(error.message || 'Guided Fix could not run right now.', 'error')
    } finally {
      setApplying(false)
    }
  }

  async function handleRunStep(step) {
    if (!step?.actionId) return

    setRunningStepId(step.id)
    try {
      const snapshot = (!looksLikeDllRepairCase(currentAnalysis) && targetExecutablePath)
        ? await ensureSnapshotAvailable()
        : null
      if (snapshot) {
        setSnapshotResult((current) => current || snapshot)
      }
      const result = await runAssistantAction(issueSignature, step.actionId, {
        approved: true,
        asAdmin: Boolean(step.action?.requires_admin),
        params: step.params || {},
      })

      const nextSteps = steps.map((item) => {
        if (item.id !== step.id) return item
        return {
          ...item,
          status: result.status || 'completed',
          output: result.output || '',
          action: result.action || item.action,
        }
      })
      setSteps(nextSteps)

      let autoVerification = null
      if (shouldAutoVerifyAfterGuidedRun(nextSteps)) {
        autoVerification = await runVerification({ silent: true })
      }

      setRunSummary((current) => ({
        source: current?.source || 'plan',
        status: autoVerification && autoVerification.status !== 'verified_fixed'
          ? (autoVerification.status === 'manual_verification_required' ? 'admin_requested' : 'partial')
          : (countPendingActionSteps(nextSteps) > 0 ? 'awaiting_approval' : 'completed'),
        executedSteps: countResolvedActionSteps(nextSteps),
        pendingSteps: countPendingActionSteps(nextSteps),
        durationSeconds: current?.durationSeconds || 0,
        snapshotReady: current?.snapshotReady || Boolean(snapshotResult) || Boolean(snapshot),
        autoVerified: current?.autoVerified || Boolean(autoVerification),
        verificationStatus: autoVerification?.status || current?.verificationStatus || '',
        verificationSummary: autoVerification?.summary || current?.verificationSummary || '',
      }))

      if (autoVerification) {
        showNotification(
          `Guided Fix step completed and then auto-verified the target app. ${verificationMessage(autoVerification.status)}`,
          verificationTone(autoVerification.status),
        )
      } else {
        showNotification(
          result.admin_requested
            ? 'Windows requested elevation for that Guided Fix step.'
            : 'Guided Fix step sent to your PC.'
        )
      }
      await checkBackend()
    } catch (error) {
      setSteps((prev) => prev.map((item) => {
        if (item.id !== step.id) return item
        return {
          ...item,
          status: 'failed',
          output: error.message || 'That step failed to execute.',
        }
      }))
      showNotification(error.message || 'That Guided Fix step failed.', 'error')
    } finally {
      setRunningStepId(null)
    }
  }

  async function handleLocalDllRepair() {
    if (!targetExecutablePath) {
      showNotification('Select the target EXE in Analyzer first so Guided Fix knows where to place the DLL.', 'error')
      return
    }

    setDllRepairBusy(true)
    setDllRepairResult(null)
    try {
      await ensureSnapshotAvailable()
      const useBundledMss32Candidates = /mss32|miles sound/i.test(`${currentAnalysis?.errorMessage || ''}\n${currentAnalysis?.explanation || ''}`)
      const result = await runLocalDllRepair({
        exePath: targetExecutablePath,
        issueText: currentAnalysis?.errorMessage || '',
        issueExplanation: currentAnalysis?.explanation || '',
        candidatePaths: useBundledMss32Candidates ? DEFAULT_MSS32_CANDIDATE_PATHS : [],
      })
      setDllRepairResult(result)
      showNotification(
        result.success
          ? 'Local DLL candidate testing found a working match.'
          : 'Local DLL candidate testing completed without a working match.',
        result.success ? 'success' : 'error',
      )
      await checkBackend()
    } catch (error) {
      showNotification(error.message || 'Local DLL repair could not run.', 'error')
    } finally {
      setDllRepairBusy(false)
    }
  }

  async function handleInstantDllAutofix() {
    if (!targetExecutablePath) {
      showNotification('Ctrl+U still needs the real EXE path for this issue before automatic DLL repair can start.', 'error')
      return
    }

    setInstantDllBusy(true)
    setRunSummary(null)
    setDllRepairResult(null)
    setRemoteRepairResult(null)
    setRemoteBrowserResult(null)

    try {
      await ensureSnapshotAvailable()
      const result = await runInstantDllAutofix({
        exePath: targetExecutablePath,
        issueText: currentAnalysis?.errorMessage || '',
        issueExplanation: currentAnalysis?.explanation || '',
        dllName: likelyDllName,
        sourceUrls: remoteSources.map((resource) => resource.url),
        maxAttempts: downloadPolicy.max_version_attempts || 5,
      })

      const matchingResource = remoteSources.find((resource) => (
        resource.url === result?.browser_result?.source_url
        || resource.url === result?.selected_source_url
      ))

      if (result?.browser_result) {
        setRemoteBrowserResult({
          resourceId: matchingResource?.id || remoteSources[0]?.id || '',
          ...result.browser_result,
          autoDeployRequested: true,
          autoDeployResult: result,
        })
      } else {
        setRemoteBrowserResult(null)
      }

      setDllRepairResult(result)
      setRemoteRepairResult(result)
      setRunSummary({
        source: 'instant_dll',
        status: result.success ? 'completed' : result.manual_verification_pending ? 'admin_requested' : 'failed',
        executedSteps: Array.isArray(result.attempts) ? result.attempts.length : 0,
        pendingSteps: result.manual_verification_pending ? 1 : 0,
        durationSeconds: 0,
      })

      showNotification(
        result.success
          ? 'Ctrl+U finished the automatic DLL repair flow and found a working candidate.'
          : result.manual_verification_pending
            ? 'Ctrl+U finished the automatic DLL repair flow. Windows now needs admin verification for the relaunch.'
            : 'Ctrl+U finished the automatic DLL repair flow, but no tested DLL cleared the issue yet.',
        result.success ? 'success' : result.manual_verification_pending ? 'success' : 'error',
      )
      await checkBackend()
    } catch (error) {
      const message = error.message || 'The full automatic DLL repair flow could not start.'
      if (
        targetExecutablePath
        && /trusted source|remote guided downloads are disabled|automatic remote download/i.test(message)
      ) {
        showNotification('Remote download was blocked, so Guided Fix is falling back to local DLL candidates.', 'error')
        await handleLocalDllRepair()
      } else {
        showNotification(message, 'error')
      }
    } finally {
      setInstantDllBusy(false)
    }
  }

  async function handleTrustSource(resource) {
    if (!resource?.host) return

    try {
      const nextTrustedDomains = Array.from(new Set([
        ...(downloadPolicy.trusted_domains || []),
        resource.host,
      ])).sort()

      const nextPolicy = await setDownloadAutomationPolicy({
        ...downloadPolicy,
        allow_remote_downloads: true,
        trusted_domains: nextTrustedDomains,
      })
      setDownloadPolicyState(nextPolicy)
      showNotification(`Trusted ${resource.host} for guided downloads.`)
    } catch (error) {
      showNotification(error.message || 'Could not trust that download domain yet.', 'error')
    }
  }

  async function handleRemoteDllRepair(resource) {
    if (!targetExecutablePath) {
      showNotification('Choose the target EXE first so Guided Fix knows where the downloaded file should be placed.', 'error')
      return
    }
    if (!resource?.url) return

    setRemoteRepairBusy(resource.id)
    setRemoteRepairResult(null)
    try {
      await ensureSnapshotAvailable()
      const result = await runRemoteDllRepair({
        exePath: targetExecutablePath,
        issueText: currentAnalysis?.errorMessage || '',
        issueExplanation: currentAnalysis?.explanation || '',
        sourceUrls: [resource.url],
      })
      setRemoteRepairResult(result)
      showNotification(
        result.success
          ? 'Trusted remote download repair found a working candidate.'
          : 'Trusted remote download repair finished without a working candidate.',
        result.success ? 'success' : 'error',
      )
      await checkBackend()
    } catch (error) {
      showNotification(error.message || 'Trusted remote download repair failed.', 'error')
    } finally {
      setRemoteRepairBusy('')
    }
  }

  async function handleOpenRemoteBrowser(resource, { autoDeploy = Boolean(targetExecutablePath) } = {}) {
    if (!resource?.url) return

    setRemoteBrowserBusy(resource.id)
    setRemoteBrowserResult(null)
    if (autoDeploy) {
      setRemoteRepairResult(null)
    }
    try {
      if (autoDeploy && targetExecutablePath) {
        await ensureSnapshotAvailable()
      }
      const result = await openRemoteDllBrowser({
        sourceUrl: resource.url,
        issueText: currentAnalysis?.errorMessage || '',
        issueExplanation: currentAnalysis?.explanation || '',
        dllName: likelyDllName,
      })

      let autoDeployResult = null
      if (autoDeploy && targetExecutablePath && result.downloaded_path) {
        autoDeployResult = await runLocalDllRepair({
          exePath: targetExecutablePath,
          issueText: currentAnalysis?.errorMessage || '',
          issueExplanation: currentAnalysis?.explanation || '',
          dllName: result.dll_name || likelyDllName,
          candidatePaths: [result.downloaded_path],
          maxAttempts: 1,
        })

        const combinedRemoteResult = {
          ...autoDeployResult,
          downloads: [
            {
              source_url: resource.url,
              version: result.selected_version || '',
              download_url: result.download_url || '',
              path: result.downloaded_path,
            },
          ],
          duplicates_removed: result.duplicates_removed || [],
          message: result.browser_closed
            ? 'Visible Selenium browser downloaded the preferred DLL candidate, then Guided Fix placed it beside the EXE and tested it automatically.'
            : 'Visible Selenium browser started the download, and Guided Fix tested the downloaded DLL automatically.',
        }

        setDllRepairResult(autoDeployResult)
        setRemoteRepairResult(combinedRemoteResult)
      } else if (autoDeploy && targetExecutablePath && !result.downloaded_path) {
        setRemoteRepairResult({
          success: false,
          manual_verification_pending: false,
          attempts: [],
          downloads: [],
          duplicates_removed: result.duplicates_removed || [],
          message: 'The Selenium browser opened, but no completed DLL download was detected yet, so Guided Fix could not auto-test the file.',
        })
      }

      setRemoteBrowserResult({
        resourceId: resource.id,
        ...result,
        autoDeployRequested: autoDeploy,
        autoDeployResult,
      })
      showNotification(
        autoDeployResult
          ? autoDeployResult.success
            ? 'Visible Selenium browser downloaded the DLL and Guided Fix tested it automatically.'
            : autoDeployResult.manual_verification_pending
              ? 'Visible Selenium browser downloaded the DLL and Guided Fix deployed it. Windows now needs admin verification.'
              : 'Visible Selenium browser downloaded the DLL, and Guided Fix tested it automatically.'
          : result.auto_download_started
            ? 'Visible Selenium browser opened and started the best matching download.'
            : 'Visible Selenium browser opened for the trusted source.',
        autoDeployResult && !autoDeployResult.success && !autoDeployResult.manual_verification_pending ? 'error' : 'success',
      )
      await checkBackend()
    } catch (error) {
      showNotification(error.message || 'Could not open the visible Selenium browser right now.', 'error')
    } finally {
      setRemoteBrowserBusy('')
    }
  }

  useEffect(() => {
    const preferredFixMode = location.state?.preferredFixMode || 'plan'
    const shouldAutoRun = Boolean(location.state?.autoRun)
    if (!shouldAutoRun || !currentAnalysis) return

    const analysisKey = String(currentAnalysis.id ?? currentAnalysis.timestamp ?? currentAnalysis.errorMessage ?? 'analysis')
    const requestKey = `${analysisKey}:${preferredFixMode}:${targetExecutablePath || 'no-exe'}`

    if (preferredFixMode === 'local_dll') {
      if (!looksLikeDllRepairCase(currentAnalysis) || !targetExecutablePath || dllRepairBusy || instantDllBusy) {
        return
      }
      if (autoRunRequestRef.current === requestKey) return
      autoRunRequestRef.current = requestKey
      navigate(location.pathname, { replace: true, state: null })
      void handleLocalDllRepair()
      return
    }

    if (preferredFixMode === 'instant_dll') {
      if (!looksLikeDllRepairCase(currentAnalysis) || !targetExecutablePath || instantDllBusy || policyLoading) {
        return
      }
      if (autoRunRequestRef.current === requestKey) return
      autoRunRequestRef.current = requestKey
      navigate(location.pathname, { replace: true, state: null })
      void handleInstantDllAutofix()
      return
    }

    if (preferredFixMode === 'remote_download') {
      const trustedSource = remoteSources.find((resource) => resource.trusted)
      if (!looksLikeDllRepairCase(currentAnalysis) || !targetExecutablePath || remoteRepairBusy || remoteBrowserBusy || policyLoading || instantDllBusy) {
        return
      }
      if (autoRunRequestRef.current === requestKey) return
      autoRunRequestRef.current = requestKey
      navigate(location.pathname, { replace: true, state: null })
      if (downloadPolicy.allow_remote_downloads && trustedSource) {
        void handleOpenRemoteBrowser(trustedSource, { autoDeploy: true })
      } else {
        void handleLocalDllRepair()
      }
      return
    }

    if (loadingPlan || applying || steps.length === 0) {
      return
    }
    if (autoRunRequestRef.current === requestKey) return

    autoRunRequestRef.current = requestKey
    navigate(location.pathname, { replace: true, state: null })
    void handleApplyFix()
  }, [
    applying,
    currentAnalysis,
    dllRepairBusy,
    instantDllBusy,
    handleInstantDllAutofix,
    handleOpenRemoteBrowser,
    downloadPolicy.allow_remote_downloads,
    downloadPolicy.max_version_attempts,
    handleApplyFix,
    handleLocalDllRepair,
    handleRemoteDllRepair,
    loadingPlan,
    location.pathname,
    location.state,
    navigate,
    policyLoading,
    remoteBrowserBusy,
    remoteRepairBusy,
    remoteSources,
    steps.length,
    targetExecutablePath,
  ])

  if (!currentAnalysis) {
    return (
      <div className="flex flex-col items-center justify-center h-64 gap-4 animate-fade-in">
        <div className="w-14 h-14 rounded-2xl bg-[#FFD166]/10 border border-[#FFD166]/20 flex items-center justify-center">
          <AlertTriangle size={24} className="text-[#FFD166]" />
        </div>
        <div className="text-center">
          <div className="text-sm font-display font-semibold text-[#E8ECF4]">No analysis loaded</div>
          <div className="text-xs text-[#4A5568] font-mono mt-1">Analyze an issue first to generate a real Guided Fix plan.</div>
        </div>
        <button
          onClick={() => navigate('/analyzer')}
          className="px-4 py-2 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/30 text-[#00F5D4] text-xs font-mono hover:bg-[#00F5D4]/20 transition-colors"
        >
          Go to Analyzer -&gt;
        </button>
      </div>
    )
  }

  return (
    <div className="space-y-5 animate-fade-in max-w-4xl">
      <div className="text-[10px] font-mono text-[#00F5D4]">// GUIDED FIX</div>

      <div className="card p-4 flex items-start gap-3">
        <div className="w-8 h-8 rounded-lg bg-[#06D6A0]/10 border border-[#06D6A0]/20 flex items-center justify-center flex-shrink-0">
          <Wrench size={14} className="text-[#06D6A0]" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1 flex-wrap">
            <span className="text-xs font-semibold text-[#E8ECF4] font-display">Guided Fix Ready</span>
            <SeverityBadge severity={currentAnalysis.severity} />
          </div>
          <div className="text-xs font-mono text-[#8892A4] break-words">{currentAnalysis.errorMessage}</div>
          <div className="text-[10px] text-[#4A5568] mt-2">
            The safest low-risk step can run automatically. Anything else stays here as a real action button instead of a fake animation.
          </div>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-[minmax(0,1.6fr)_minmax(280px,0.9fr)]">
        <div className="card p-4 space-y-3">
          <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">CURRENT DIAGNOSIS</div>
          <div className="text-sm text-[#E8ECF4]">{currentAnalysis.explanation}</div>
          {currentAnalysis.fix && (
            <div className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-xs font-mono text-[#AAB4C5] whitespace-pre-line">
              {currentAnalysis.fix}
            </div>
          )}
        </div>

        <div className="card p-4 space-y-3">
          <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">RUN SUMMARY</div>
          {instantDllBusy ? (
            <div className="text-xs font-mono text-[#AAB4C5] flex items-center gap-2">
              <Loader2 size={12} className="animate-spin" />
              Ctrl+U started the automatic DLL repair flow. Guided Fix is downloading, placing, and testing candidates now.
            </div>
          ) : runSummary ? (
            <>
              <div className="text-sm text-[#E8ECF4]">
                {runSummary.source === 'instant_dll'
                  ? `${runSummary.executedSteps} DLL candidate${runSummary.executedSteps === 1 ? '' : 's'} ${runSummary.executedSteps === 1 ? 'was' : 'were'} tested automatically.`
                  : `${runSummary.executedSteps} safe step${runSummary.executedSteps === 1 ? '' : 's'} ran automatically.`}
              </div>
              <div className="text-xs text-[#8892A4] font-mono">
                {runSummary.pendingSteps} step{runSummary.pendingSteps === 1 ? '' : 's'} still ready for approval • {runSummary.durationSeconds.toFixed(2)}s
              </div>
              {runSummary.snapshotReady && (
                <div className="text-[11px] font-mono text-[#7DD3FC]">
                  Safety snapshot is ready if you need to roll back.
                </div>
              )}
              {runSummary.autoVerified && runSummary.verificationStatus && (
                <div className={`text-[11px] font-mono ${
                  runSummary.verificationStatus === 'verified_fixed'
                    ? 'text-[#7BE3C2]'
                    : runSummary.verificationStatus === 'manual_verification_required'
                      ? 'text-[#FFD166]'
                      : 'text-[#FF7B7B]'
                }`}>
                  Auto verification: {runSummary.verificationStatus} • {runSummary.verificationSummary}
                </div>
              )}
              <div className={`inline-flex items-center gap-2 px-2.5 py-1 rounded border text-[10px] font-mono ${statusMeta(runSummary.status).className}`}>
                {statusMeta(runSummary.status).label}
              </div>
            </>
          ) : (
            <div className="text-xs font-mono text-[#4A5568]">Run Guided Fix once and this panel will show what really executed.</div>
          )}

          <button
            onClick={handleApplyFix}
            disabled={applying || loadingPlan || steps.length === 0 || instantDllBusy}
            className="flex items-center gap-2 px-5 py-2.5 rounded-lg bg-[#06D6A0]/10 border border-[#06D6A0]/30 text-[#06D6A0] text-sm font-mono font-medium hover:bg-[#06D6A0]/20 disabled:opacity-60 disabled:cursor-not-allowed transition-all"
          >
            {applying ? <><Loader2 size={14} className="animate-spin" /> Running Guided Fix...</> : <><Play size={14} /> Run Guided Fix</>}
          </button>
        </div>
      </div>

      <div className="card p-4 space-y-4">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div>
            <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">SAFETY SNAPSHOT + VERIFICATION</div>
            <div className="mt-1 text-sm text-[#E8ECF4]">
              Guided Fix can create a scoped rollback snapshot before risky repair work, then relaunch the target EXE and classify what happened afterward.
            </div>
          </div>
          {targetExecutablePath && (
            <div className="text-[10px] font-mono text-[#4A5568] break-all">
              Target: {targetExecutablePath}
            </div>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => handleCreateSnapshot()}
            disabled={snapshotBusy || !targetExecutablePath}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#3B82F6]/10 border border-[#3B82F6]/25 text-[#9CC7FF] text-xs font-mono hover:bg-[#3B82F6]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {snapshotBusy ? <Loader2 size={12} className="animate-spin" /> : <FolderOpen size={12} />}
            {snapshotBusy ? 'Creating snapshot...' : 'Create safety snapshot'}
          </button>

          <button
            onClick={handleRestoreSnapshot}
            disabled={rollbackBusy || !snapshotResult}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#FFD166]/10 border border-[#FFD166]/25 text-[#FFD166] text-xs font-mono hover:bg-[#FFD166]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {rollbackBusy ? <Loader2 size={12} className="animate-spin" /> : <AlertTriangle size={12} />}
            {rollbackBusy ? 'Rolling back...' : 'Rollback snapshot'}
          </button>

          <button
            onClick={handleVerifyTarget}
            disabled={verificationBusy || !targetExecutablePath}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#06D6A0]/10 border border-[#06D6A0]/25 text-[#7BE3C2] text-xs font-mono hover:bg-[#06D6A0]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {verificationBusy ? <Loader2 size={12} className="animate-spin" /> : <CheckCircle2 size={12} />}
            {verificationBusy ? 'Verifying launch...' : 'Verify target app now'}
          </button>
        </div>

        {snapshotResult && (
          <div className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5] space-y-2">
            <div><span className="text-[#4A5568]">Snapshot:</span> {snapshotResult.snapshot_id}</div>
            <div><span className="text-[#4A5568]">Summary:</span> {snapshotResult.summary}</div>
            {snapshotResult.restore_point?.message && (
              <div><span className="text-[#4A5568]">Restore point:</span> {snapshotResult.restore_point.status} • {snapshotResult.restore_point.message}</div>
            )}
            {snapshotResult.snapshot_path && (
              <div className="break-all"><span className="text-[#4A5568]">Saved at:</span> {snapshotResult.snapshot_path}</div>
            )}
          </div>
        )}

        {verificationResult && (
          <div className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5] space-y-2">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[#E8ECF4]">Verification result</span>
              <span className={`px-1.5 py-0.5 rounded border ${
                verificationResult.status === 'verified_fixed'
                  ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#06D6A0]'
                  : verificationResult.status === 'manual_verification_required'
                    ? 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFD166]'
                    : 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FF7B7B]'
              }`}>
                {verificationResult.status}
              </span>
            </div>
            <div>{verificationResult.summary}</div>
            {verificationResult.launch?.window_title && (
              <div className="break-words"><span className="text-[#4A5568]">Window:</span> {verificationResult.launch.window_title}</div>
            )}
            {verificationResult.launch?.pid && (
              <div><span className="text-[#4A5568]">PID:</span> {verificationResult.launch.pid}</div>
            )}
            {verificationResult.cleanup?.message && (
              <div><span className="text-[#4A5568]">Pre-launch cleanup:</span> {verificationResult.cleanup.message}</div>
            )}
          </div>
        )}
      </div>

      {(canTryLocalDllRepair || (looksLikeDllRepairCase(currentAnalysis) && !targetExecutablePath)) && (
        <div className="card p-4 space-y-4">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div>
              <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">LOCAL DLL REPAIR</div>
              <div className="mt-1 text-sm text-[#E8ECF4]">
                Guided Fix can test local DLL candidates, scan them, place them beside the EXE, then relaunch the program and watch for the same error.
              </div>
            </div>

            <button
              onClick={handleLocalDllRepair}
              disabled={dllRepairBusy || !canTryLocalDllRepair}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#4F8CFF]/10 border border-[#4F8CFF]/30 text-[#B6D3FF] text-xs font-mono hover:bg-[#4F8CFF]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {dllRepairBusy ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
              {dllRepairBusy ? 'Testing DLL candidates...' : 'Try Local DLL Candidates'}
            </button>
          </div>

          {targetExecutablePath ? (
            <div className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5] break-all">
              <span className="text-[#4A5568]">Target EXE:</span> {targetExecutablePath}
            </div>
          ) : (
            <div className="rounded-xl border border-[#FFD166]/25 bg-[#FFD166]/10 p-3 text-[11px] font-mono text-[#FFD166] space-y-3">
              <div>
                Select the EXE in Analyzer or choose it here before running local DLL repair.
              </div>
              <button
                onClick={chooseExecutable}
                className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#11161F] border border-[#FFD166]/25 text-[#FFD166] hover:bg-[#151B25] transition-colors cursor-pointer"
              >
                <FolderOpen size={12} />
                Choose EXE Here
              </button>
            </div>
          )}

          {dllRepairResult && (
            <div className="space-y-3">
              <div className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5]">
                <div><span className="text-[#4A5568]">DLL:</span> {dllRepairResult.dll_name || 'unknown'}</div>
                {dllRepairResult.expected_export && (
                  <div className="mt-1"><span className="text-[#4A5568]">Expected export:</span> {dllRepairResult.expected_export}</div>
                )}
                <div className="mt-1">
                  <span className="text-[#4A5568]">Result:</span>{' '}
                  {dllRepairResult.success
                    ? 'working candidate found'
                    : dllRepairResult.manual_verification_pending
                      ? 'candidate deployed and waiting for admin/manual verification'
                      : 'no working candidate found'}
                </div>
                {dllRepairResult.backup_path && (
                  <div className="mt-1 break-all"><span className="text-[#4A5568]">Backup:</span> {dllRepairResult.backup_path}</div>
                )}
                {Array.isArray(dllRepairResult.attemptStrategy || dllRepairResult.attempt_strategy) && (dllRepairResult.attemptStrategy || dllRepairResult.attempt_strategy).length > 0 ? (
                  <div className="mt-1 break-words"><span className="text-[#4A5568]">Attempt order:</span> {(dllRepairResult.attemptStrategy || dllRepairResult.attempt_strategy).join(' -> ')}</div>
                ) : null}
                {dllRepairResult.restored_original ? (
                  <div className="mt-1 text-[#FFD166]">The original DLL was restored after all attempts failed.</div>
                ) : null}
                {dllRepairResult.manual_verification_pending ? (
                  <div className="mt-1 text-[#FFD166]">The tested DLL is still beside the EXE so you can approve UAC and verify the launch manually.</div>
                ) : null}
              </div>

              <div className="space-y-2">
                {Array.isArray(dllRepairResult.attempts) && dllRepairResult.attempts.map((attempt, index) => (
                  <div key={`${attempt.source_path}-${index}`} className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5] space-y-2">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-[#E8ECF4]">
                        {attempt.status === 'success'
                          ? 'Worked'
                          : attempt.status === 'failed'
                            ? 'Failed'
                            : attempt.status === 'admin_requested'
                              ? 'Needs admin verification'
                              : 'Skipped'}
                      </span>
                      {attempt.metadata?.file_version && (
                        <span className="px-1.5 py-0.5 rounded border border-[#2A3244] bg-[#11161F] text-[#8892A4]">
                          version {attempt.metadata.file_version}
                        </span>
                      )}
                      {attempt.metadata?.export_match ? (
                        <span className="px-1.5 py-0.5 rounded border border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#06D6A0]">
                          export matched
                        </span>
                      ) : null}
                    </div>
                    <div className="break-all"><span className="text-[#4A5568]">Source:</span> {attempt.source_path}</div>
                    {attempt.deployed_path && (
                      <div className="break-all"><span className="text-[#4A5568]">Deployed to:</span> {attempt.deployed_path}</div>
                    )}
                    <div>{attempt.message}</div>
                    <div className="text-[#8892A4]">
                      Defender: {attempt.defender_scan?.status || 'skipped'} • VirusTotal: {attempt.virustotal?.status || 'skipped'}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {looksLikeDllRepairCase(currentAnalysis) && remoteSources.length > 0 && (
        <div className="card p-4 space-y-4">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div>
              <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">TRUSTED REMOTE DOWNLOAD REPAIR</div>
              <div className="mt-1 text-sm text-[#E8ECF4]">
                Guided Fix can browse selected trusted sources, retrieve candidate downloads, scan them, place them beside the EXE, then relaunch the program and verify the result.
              </div>
            </div>
            <div className="text-[10px] font-mono text-[#4A5568]">
              {policyLoading ? 'Loading policy...' : downloadPolicy.allow_remote_downloads ? 'Remote downloads enabled' : 'Remote downloads disabled'}
            </div>
          </div>

          {!targetExecutablePath && (
            <div className="rounded-xl border border-[#FFD166]/25 bg-[#FFD166]/10 p-3 text-[11px] font-mono text-[#FFD166]">
              Choose the target EXE first so downloaded candidates know exactly where to be deployed.
            </div>
          )}

          <div className="space-y-3">
            {remoteSources.map((resource) => (
              <div key={resource.id} className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 space-y-3">
                <div className="flex items-start justify-between gap-3 flex-wrap">
                  <div className="min-w-0">
                    <div className="text-xs text-[#E8ECF4] break-words">{resource.label}</div>
                    <div className="mt-1 text-[10px] font-mono text-[#4A5568] break-all">{resource.url}</div>
                    <div className="mt-2 flex items-center gap-2 flex-wrap">
                      <span className={`px-1.5 py-0.5 rounded border text-[10px] font-mono ${
                        resource.trusted
                          ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#06D6A0]'
                          : 'border-[#FFD166]/30 bg-[#FFD166]/10 text-[#FFD166]'
                      }`}>
                        {resource.trusted ? 'trusted' : 'needs trust'}
                      </span>
                      <span className="px-1.5 py-0.5 rounded border border-[#2A3244] bg-[#11161F] text-[10px] font-mono text-[#8892A4]">
                        {resource.host || 'unknown host'}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 flex-wrap">
                    {!resource.trusted ? (
                      <button
                        onClick={() => handleTrustSource(resource)}
                        className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#FFD166]/10 border border-[#FFD166]/30 text-[#FFD166] text-xs font-mono hover:bg-[#FFD166]/20 transition-colors cursor-pointer"
                      >
                        Trust Domain
                      </button>
                    ) : (
                      <>
                        <button
                          onClick={() => handleOpenRemoteBrowser(resource, { autoDeploy: Boolean(targetExecutablePath) })}
                          disabled={!downloadPolicy.allow_remote_downloads || remoteBrowserBusy === resource.id}
                          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#11161F] border border-[#00F5D4]/30 text-[#00F5D4] text-xs font-mono hover:bg-[#151B25] disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer"
                        >
                          {remoteBrowserBusy === resource.id ? <Loader2 size={12} className="animate-spin" /> : <ExternalLink size={12} />}
                          {remoteBrowserBusy === resource.id ? 'Opening browser...' : targetExecutablePath ? 'Open Browser + Auto Try' : 'Open Selenium Browser'}
                        </button>
                        <button
                          onClick={() => handleRemoteDllRepair(resource)}
                          disabled={!targetExecutablePath || !downloadPolicy.allow_remote_downloads || remoteRepairBusy === resource.id}
                          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#4F8CFF]/10 border border-[#4F8CFF]/30 text-[#B6D3FF] text-xs font-mono hover:bg-[#4F8CFF]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer"
                        >
                          {remoteRepairBusy === resource.id ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
                          {remoteRepairBusy === resource.id ? 'Running remote repair...' : 'Download + Try Automatically'}
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {remoteBrowserResult?.resourceId === resource.id && (
                  <div className="rounded-xl border border-[#1E2433] bg-[#0D131C] p-3 text-[11px] font-mono text-[#AAB4C5] space-y-1">
                    <div className="text-[#E8ECF4]">Visible Selenium browser session launched.</div>
                    {remoteBrowserResult.opened_url ? <div className="break-all"><span className="text-[#4A5568]">Opened URL:</span> {remoteBrowserResult.opened_url}</div> : null}
                    {remoteBrowserResult.selected_version ? <div><span className="text-[#4A5568]">Selected version:</span> {remoteBrowserResult.selected_version}</div> : null}
                    {remoteBrowserResult.candidate_page_url ? <div className="break-all"><span className="text-[#4A5568]">Version page:</span> {remoteBrowserResult.candidate_page_url}</div> : null}
                    {remoteBrowserResult.download_url ? <div className="break-all"><span className="text-[#4A5568]">Download URL:</span> {remoteBrowserResult.download_url}</div> : null}
                    {remoteBrowserResult.downloaded_path ? <div className="break-all"><span className="text-[#4A5568]">Downloaded file:</span> {remoteBrowserResult.downloaded_path}</div> : null}
                    {remoteBrowserResult.downloads_dir ? <div className="break-all"><span className="text-[#4A5568]">Download folder:</span> {remoteBrowserResult.downloads_dir}</div> : null}
                    {remoteBrowserResult.browser_closed ? <div className="text-[#06D6A0]">Browser closed automatically after the download completed.</div> : null}
                    {remoteBrowserResult.autoDeployRequested && remoteBrowserResult.downloaded_path ? (
                      <div className="text-[#06D6A0]">
                        Guided Fix used the downloaded file immediately, so you do not need to run Local DLL Repair separately.
                      </div>
                    ) : null}
                    {Array.isArray(remoteBrowserResult.duplicates_removed) && remoteBrowserResult.duplicates_removed.length > 0 ? (
                      <div className="text-[#FFD166] break-words">
                        Removed duplicate file{remoteBrowserResult.duplicates_removed.length === 1 ? '' : 's'}: {remoteBrowserResult.duplicates_removed.join(', ')}
                      </div>
                    ) : null}
                    <div className="text-[#8892A4]">
                      {remoteBrowserResult.autoDeployRequested && remoteBrowserResult.downloaded_path
                        ? 'The browser finished the download, closed itself, and Guided Fix moved straight into DLL deployment and launch verification.'
                        : remoteBrowserResult.browser_closed
                        ? 'The download finished and the browser closed itself so Guided Fix can continue with a clean file set.'
                        : remoteBrowserResult.auto_download_started
                        ? 'The browser already tried to start the matching download. If Chrome warns about file safety, keep it there and continue.'
                        : 'The browser is open on the trusted source. If the site or Chrome asks for confirmation, complete it there and come back to Guided Fix.'}
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>

          {remoteRepairResult && (
            <div className="space-y-3">
              <div className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5] space-y-1">
                <div>
                  <span className="text-[#4A5568]">Result:</span>{' '}
                  {remoteRepairResult.success
                    ? 'working candidate found'
                    : remoteRepairResult.manual_verification_pending
                      ? 'candidate deployed and waiting for admin/manual verification'
                      : 'no working candidate found'}
                </div>
                {remoteRepairResult.message ? <div>{remoteRepairResult.message}</div> : null}
                {Array.isArray(remoteRepairResult.attemptStrategy || remoteRepairResult.attempt_strategy) && (remoteRepairResult.attemptStrategy || remoteRepairResult.attempt_strategy).length > 0 ? (
                  <div className="break-words"><span className="text-[#4A5568]">Attempt order:</span> {(remoteRepairResult.attemptStrategy || remoteRepairResult.attempt_strategy).join(' -> ')}</div>
                ) : null}
                {remoteRepairResult.manual_verification_pending ? (
                  <div className="text-[#FFD166]">The downloaded DLL candidate is still in place beside the EXE so you can confirm the admin launch manually.</div>
                ) : null}
                {Array.isArray(remoteRepairResult.blocked_sources) && remoteRepairResult.blocked_sources.length > 0 ? (
                  <div className="text-[#FFD166]">Some sources were skipped because their domains are not trusted yet.</div>
                ) : null}
              </div>

              {Array.isArray(remoteRepairResult.downloads) && remoteRepairResult.downloads.length > 0 && (
                <div className="space-y-2">
                  {remoteRepairResult.downloads.map((download, index) => (
                    <div key={`${download.download_url || download.path || index}`} className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5] space-y-1">
                      {download.version ? <div><span className="text-[#4A5568]">Version:</span> {download.version}</div> : null}
                      {download.download_url ? <div className="break-all"><span className="text-[#4A5568]">Download:</span> {download.download_url}</div> : null}
                      {download.final_url ? <div className="break-all"><span className="text-[#4A5568]">Final URL:</span> {download.final_url}</div> : null}
                      {download.path ? <div className="break-all"><span className="text-[#4A5568]">Saved file:</span> {download.path}</div> : null}
                      {download.error ? <div className="text-[#FF8B8B]">{download.error}</div> : null}
                    </div>
                  ))}
                </div>
              )}

              {Array.isArray(remoteRepairResult.duplicates_removed) && remoteRepairResult.duplicates_removed.length > 0 ? (
                <div className="rounded-xl border border-[#FFD166]/25 bg-[#FFD166]/10 p-3 text-[11px] font-mono text-[#FFD166] break-words">
                  Removed duplicate file{remoteRepairResult.duplicates_removed.length === 1 ? '' : 's'}: {remoteRepairResult.duplicates_removed.join(', ')}
                </div>
              ) : null}
            </div>
          )}
        </div>
      )}

      <div>
        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">GUIDED STEPS</div>
        <div className="card overflow-hidden">
          {loadingPlan ? (
            <>
              <div className="px-4 py-4 text-xs font-mono text-[#4A5568] border-b border-[#1E2433] flex items-center gap-2">
                <Loader2 size={14} className="animate-spin" />
                Preparing the fix lanes. Safer actions and richer repair paths will appear as soon as they are ranked.
              </div>
              <GuidedStepSkeleton />
              <GuidedStepSkeleton />
              <GuidedStepSkeleton />
            </>
          ) : steps.length === 0 ? (
            <div className="px-4 py-6 text-sm font-mono text-[#4A5568]">No guided steps available yet for this issue.</div>
          ) : (
            steps.map((step) => {
              const riskColor = RISK_COLOR[step.risk] || '#8892A4'
              const stepStatus = statusMeta(step.status)
              const running = runningStepId === step.id

              return (
                <div key={step.id} className="border-b border-[#1E2433] last:border-0 px-4 py-4 space-y-3">
                  <div className="flex items-start gap-3">
                    <div className="w-6 h-6 rounded-full bg-[#11161F] border border-[#2A3244] text-[#8892A4] text-[10px] font-mono flex items-center justify-center mt-0.5">
                      {step.id}
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-sm font-medium text-[#E8ECF4]">{step.label}</span>
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded border" style={{ color: riskColor, borderColor: `${riskColor}30`, background: `${riskColor}10` }}>
                          {step.risk} risk
                        </span>
                        <span className={`text-[10px] font-mono px-1.5 py-0.5 rounded border ${stepStatus.className}`}>
                          {stepStatus.label}
                        </span>
                        {step.kind !== 'info' && (
                          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded border border-[#2A3244] text-[#8892A4] bg-[#11161F]">
                            {step.kind}
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-[#AAB4C5] mt-1">{step.desc}</div>
                      <div className="text-[10px] font-mono text-[#4A5568] mt-2">{step.duration}</div>
                    </div>
                  </div>

                  {step.output && (
                    <div className="ml-9 rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5] whitespace-pre-line break-words">
                      {step.output}
                    </div>
                  )}

                  {isRunnable(step) && (
                    <div className="ml-9 flex items-center gap-2 flex-wrap">
                      <button
                        onClick={() => handleRunStep(step)}
                        disabled={running || applying}
                        className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/30 text-[#00F5D4] text-xs font-mono hover:bg-[#00F5D4]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                      >
                        {running ? <Loader2 size={12} className="animate-spin" /> : step.action?.kind === 'url' ? <ExternalLink size={12} /> : <Play size={12} />}
                        {step.action?.requires_admin ? 'Allow & Request Admin' : 'Run This Step'}
                      </button>
                      <div className="text-[10px] text-[#4A5568] font-mono">
                        {step.autoRun ? 'This step can be auto-run by Guided Fix.' : 'This step waits for your click so the app does not act blindly.'}
                      </div>
                    </div>
                  )}
                </div>
              )
            })
          )}
        </div>
      </div>

      <div className="card p-4 border border-[#1E2433] bg-[#0B1018]">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-[#00F5D4]/10 border border-[#00F5D4]/20 flex items-center justify-center">
            <CheckCircle2 size={18} className="text-[#00F5D4]" />
          </div>
          <div>
            <div className="text-sm font-display font-semibold text-[#E8ECF4]">What changed</div>
            <div className="text-xs text-[#4A5568] font-mono mt-0.5">
              Guided Fix now uses real action steps and official resources instead of a timed animation-only walkthrough.
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
