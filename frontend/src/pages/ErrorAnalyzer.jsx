import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Search, Loader2, Copy, CheckCheck, ChevronRight, Terminal, ImagePlus, Trash2, ExternalLink, FolderOpen, Wrench, Play, Info, FileText, ChevronDown } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import SeverityBadge from '../components/SeverityBadge'
import {
  analyzeError,
  analyzeErrorImage,
  getDependencyDoctorReport,
  getRepairIntelligence,
  resolveExecutablePathFromHints,
  runAssistantAction,
} from '../utils/api'
import { useApp } from '../utils/AppContext'

function isPackagedDesktopApp() {
  return typeof window !== 'undefined' && ('__TAURI__' in window || '__TAURI_INTERNALS__' in window || '__TAURI_IPC__' in window)
}

async function getTauriDialogApi() {
  return import('@tauri-apps/api/dialog')
}

async function getTauriFsApi() {
  return import('@tauri-apps/api/fs')
}

function looksLikeBackendStartupIssue(message) {
  const text = String(message || '').toLowerCase()
  return (
    text.includes('backend unavailable') ||
    text.includes('backend is starting') ||
    text.includes('backend could not be reached') ||
    text.includes('wait a few seconds') ||
    text.includes('unable to connect') ||
    text.includes('remote server') ||
    text.includes('failed to fetch') ||
    text.includes('networkerror')
  )
}

function sanitizeFailureReason(message) {
  const text = String(message || '').trim()
  if (!text) return ''
  if (/^local assistant ready\.?$/i.test(text)) return ''
  return text
}

function buildLocalFallback(errorText, language, source = 'text', failureReason = '') {
  const reason = sanitizeFailureReason(failureReason)
  const backendIssue = looksLikeBackendStartupIssue(reason)
  const providerIssue = /gemini|openai|image analysis|api key|quota|transient|provider/i.test(reason)

  let explanation = 'The analyzer could not complete this request, so this is a local fallback result instead of a persisted server analysis.'
  let fix = 'Retry the analysis in a moment, or paste the visible error text manually to get an immediate diagnosis.'
  let causes = ['Transient backend failure', 'Provider request failure', 'Screenshot extraction did not complete']

  if (backendIssue) {
    explanation = 'The analyzer could not reach the local backend in time, so this is a local fallback result instead of a persisted server analysis.'
    fix = 'Wait a few seconds for the bundled backend to finish starting, then retry the analysis. If this keeps happening, relaunch the desktop app so the packaged backend can restart cleanly.'
    causes = ['Packaged backend still starting', 'Bundled backend failed to launch', 'API port not reachable']
  } else if (providerIssue) {
    explanation = 'The screenshot reached the backend, but the configured image-reading provider could not extract text from it right now.'
    fix = 'Retry after fixing the configured model provider, or paste the visible error text manually to analyze it without screenshot OCR.'
    causes = ['Model provider unavailable', 'Expired or invalid API key', 'Screenshot OCR request failed']
  }

  if (reason) {
    explanation = `${explanation} ${reason}`.trim()
  }

  return {
    id: -Date.now(),
    timestamp: new Date().toISOString(),
    errorMessage: errorText,
    language: language || 'Windows',
    severity: 'info',
    explanation,
    fix,
    causes,
    confidence: 20,
    resources: [],
    source,
    extractedText: source === 'image' ? errorText : '',
  }
}

function delay(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

async function runAnalysisWithRetry(task, { attempts = 1 } = {}) {
  let lastError = null

  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      return await task()
    } catch (error) {
      lastError = error
      if (attempt >= attempts || !looksLikeBackendStartupIssue(error?.message)) {
        throw error
      }
      await delay(Math.min(900 * attempt, 2000))
    }
  }

  throw lastError || new Error('Analysis did not complete.')
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Could not read the pasted screenshot.'))
    reader.readAsDataURL(file)
  })
}

function normalizeShortcutContext(capture = {}) {
  return {
    note: String(capture.note || '').trim(),
    windowTitle: String(capture.windowTitle || capture.name || '').trim(),
    processId: capture.processId ?? null,
    processName: String(capture.processName || '').trim(),
    processPath: String(capture.processPath || '').trim(),
    processPathSource: String(capture.processPathSource || '').trim(),
    workingSetMb: Number.isFinite(Number(capture.workingSetMb)) ? Number(capture.workingSetMb) : null,
  }
}

function buildAnalyzerContext({ shortcutContext = null, selectedExecutablePath = '', selectedLogPath = '', typedNote = '' } = {}) {
  const parts = []
  const note = String(typedNote || '').trim()
  const exePath = String(selectedExecutablePath || '').trim()
  const logPath = String(selectedLogPath || '').trim()

  if (shortcutContext?.windowTitle) {
    parts.push(`Window title: ${shortcutContext.windowTitle}`)
  }
  if (shortcutContext?.processName) {
    const pidSuffix = shortcutContext.processId ? ` (PID ${shortcutContext.processId})` : ''
    parts.push(`Process: ${shortcutContext.processName}${pidSuffix}`)
  }
  if (shortcutContext?.processPath) {
    parts.push(`Executable path: ${shortcutContext.processPath}`)
  } else if (exePath) {
    parts.push(`Executable path: ${exePath}`)
  }
  if (logPath) {
    parts.push(`Log file: ${logPath}`)
  }
  if (shortcutContext?.processPathSource) {
    parts.push(`Path source: ${shortcutContext.processPathSource}`)
  }
  if (shortcutContext?.workingSetMb) {
    parts.push(`Working set: ${shortcutContext.workingSetMb} MB`)
  }
  if (note) {
    parts.push(`User note: ${note}`)
  }

  return parts.join('\n')
}

function extractExecutablePath(text = '') {
  const match = String(text || '').match(/[A-Za-z]:\\[^\r\n"]+?\.exe/gi)
  if (!match || match.length === 0) return ''
  return String(match[0] || '').trim()
}

const EXAMPLE_ERRORS = [
  'The code execution cannot proceed because VCRUNTIME140.dll was not found.',
  "'java' is not recognized as an internal or external command",
  'Wi-Fi connected but no internet access',
  'This app cannot access your camera',
]
const ANALYZER_ROTATING_EXAMPLES = [
  'Drop in a crash dialog, startup failure, or exact Windows error text.',
  'Try a launcher log, stack trace, or install failure report.',
  'Paste a screenshot note and let Ctrl+U fill the window context.',
  'Select an EXE or log file first when the issue belongs to one app.',
]
const DLL_REPAIR_PATTERN = /\b(?:\.dll|entry point|dynamic link library|mss32|miles sound)\b/i
const ANALYSIS_STAGES = [
  'Reading the visible text and window context',
  'Matching the closest issue profile',
  'Ranking the safest fixes and resources',
  'Preparing the guided path and history entry',
]

export default function ErrorAnalyzer() {
  const location = useLocation()
  const navigate = useNavigate()
  const { prependHistoryEntry, showNotification, setCurrentAnalysis } = useApp()
  const [errorText, setErrorText] = useState('')
  const [language, setLanguage] = useState('')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [analysisStage, setAnalysisStage] = useState(0)
  const [copied, setCopied] = useState(false)
  const [repairIntelligence, setRepairIntelligence] = useState(null)
  const [repairIntelligenceLoading, setRepairIntelligenceLoading] = useState(false)
  const [repairIntelligenceError, setRepairIntelligenceError] = useState('')
  const [dependencyDoctor, setDependencyDoctor] = useState(null)
  const [dependencyDoctorLoading, setDependencyDoctorLoading] = useState(false)
  const [dependencyDoctorError, setDependencyDoctorError] = useState('')
  const [dependencyActionKey, setDependencyActionKey] = useState('')
  const [pastedImage, setPastedImage] = useState(null)
  const [shortcutContext, setShortcutContext] = useState(null)
  const [selectedExecutablePath, setSelectedExecutablePath] = useState('')
  const [selectedLogPath, setSelectedLogPath] = useState('')
  const [selectedLogLabel, setSelectedLogLabel] = useState('')
  const [sourceAction, setSourceAction] = useState('manual')
  const [exampleIndex, setExampleIndex] = useState(0)
  const [inputFocused, setInputFocused] = useState(false)
  const consumedShortcutRef = useRef(null)
  const intelligenceRequestRef = useRef(0)
  const shortcutHelpText = isPackagedDesktopApp()
    ? 'Ctrl+U captures the active window straight into Analyzer.'
    : 'Ctrl+U captures a selected window or screen straight into Analyzer.'
  const analyzerInfoText = `Issue Analyzer turns pasted error text, screenshots, logs, and app context into a guided diagnosis. ${shortcutHelpText}`
  const resultTargetExecutablePath = String(result?.targetExecutablePath || selectedExecutablePath || '').trim()
  const showAnimatedExample = !errorText && !inputFocused
  const issueInputPlaceholder = showAnimatedExample
    ? ''
    : 'Paste the error text, crash log snippet, or a short note about the screenshot...'
  const resultLooksLikeDllRepair = useMemo(() => {
    const haystack = `${result?.errorMessage || ''}\n${result?.explanation || ''}\n${result?.fix || ''}`
    return DLL_REPAIR_PATTERN.test(haystack)
  }, [result])

  useEffect(() => {
    if (!showAnimatedExample) return undefined
    const timer = window.setInterval(() => {
      setExampleIndex((current) => (current + 1) % ANALYZER_ROTATING_EXAMPLES.length)
    }, 2800)
    return () => window.clearInterval(timer)
  }, [showAnimatedExample])

  useEffect(() => {
    if (!loading) {
      setAnalysisStage(0)
      return undefined
    }

    const timers = ANALYSIS_STAGES.map((_, index) => window.setTimeout(() => {
      setAnalysisStage(index)
    }, 420 * index))

    return () => {
      timers.forEach((timerId) => window.clearTimeout(timerId))
    }
  }, [loading])

  async function handlePaste(event) {
    const items = Array.from(event.clipboardData?.items || [])
    const imageItem = items.find((item) => item.type.startsWith('image/'))
    if (!imageItem) return

    event.preventDefault()
    const file = imageItem.getAsFile()
    if (!file) return

    try {
      const dataUrl = await readFileAsDataUrl(file)
      setPastedImage({
        dataUrl,
        name: file.name || 'Pasted screenshot',
        mimeType: file.type || 'image/png',
      })
      showNotification('Screenshot pasted. Click Analyze Issue to extract the visible error text.')
    } catch (error) {
      showNotification(error.message || 'Could not read the pasted screenshot.', 'error')
    }
  }

  function clearPastedImage() {
    setPastedImage(null)
    setShortcutContext(null)
  }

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
        setSelectedExecutablePath(selected.trim())
        showNotification('Executable path selected for analyzer context.')
      }
    } catch (error) {
      showNotification(error.message || 'Could not open the executable picker.', 'error')
    }
  }

  async function chooseLogFile() {
    if (!isPackagedDesktopApp()) {
      showNotification('Log-file selection is available in the packaged desktop app.', 'error')
      return
    }

    try {
      const { open } = await getTauriDialogApi()
      const selected = await open({
        multiple: false,
        directory: false,
        filters: [
          { name: 'Logs', extensions: ['log', 'txt', 'json', 'xml', 'dmp', 'mdmp'] },
          { name: 'All files', extensions: ['*'] },
        ],
      })

      if (typeof selected !== 'string' || !selected.trim()) return

      const path = selected.trim()
      const { readTextFile } = await getTauriFsApi()
      let fileText = ''
      try {
        fileText = await readTextFile(path)
      } catch {
        fileText = ''
      }

      const normalizedText = String(fileText || '').replace(/\0/g, '').trim()
      const limitedText = normalizedText ? normalizedText.slice(0, 20000) : ''
      const fileName = path.split(/[/\\]/).pop() || path

      setSelectedLogPath(path)
      setSelectedLogLabel(fileName)
      if (limitedText) {
        setErrorText(limitedText)
        showNotification('Log file loaded into the analyzer. Review the text and run analysis when ready.')
      } else {
        showNotification('Log file selected. This file could not be previewed as plain text, but the path is now attached as context.')
      }
    } catch (error) {
      showNotification(error.message || 'Could not open the log-file picker.', 'error')
    }
  }

  function clearSelectedSources() {
    setSelectedExecutablePath('')
    setSelectedLogPath('')
    setSelectedLogLabel('')
    setShortcutContext(null)
    setPastedImage(null)
    showNotification('Analyzer sources cleared.')
  }

  useEffect(() => {
    if (sourceAction === 'manual') return
    if (sourceAction === 'exe') {
      void chooseExecutable()
    } else if (sourceAction === 'log') {
      void chooseLogFile()
    } else if (sourceAction === 'clear') {
      clearSelectedSources()
    }
    setSourceAction('manual')
  }, [sourceAction])

  const tryResolveExecutablePath = useCallback(async (contextCandidate = null) => {
    const context = contextCandidate || shortcutContext
    const existingPath = String(context?.processPath || selectedExecutablePath || '').trim()
    if (existingPath) {
      return {
        path: existingPath,
        source: String(context?.processPathSource || '').trim(),
      }
    }

    const processName = String(context?.processName || '').trim()
    const windowTitle = String(context?.windowTitle || '').trim()
    const note = String(context?.note || '').trim()
    if (!isPackagedDesktopApp() || (!processName && !windowTitle && !note)) {
      return { path: '', source: '' }
    }

    try {
      const resolved = await resolveExecutablePathFromHints({ processName, windowTitle, note })
      const nextPath = String(resolved?.path || '').trim()
      if (!nextPath) {
        return { path: '', source: '' }
      }

      const nextSource = String(resolved?.source || '').trim()
      setSelectedExecutablePath(nextPath)
      setShortcutContext((prev) => {
        const base = prev || context || {}
        return {
          ...base,
          processPath: nextPath,
          processPathSource: nextSource || base.processPathSource || 'resolver',
        }
      })
      return { path: nextPath, source: nextSource }
    } catch {
      return { path: '', source: '' }
    }
  }, [selectedExecutablePath, shortcutContext])

  const analyzeIssue = useCallback(async ({ text = '', image = null, selectedLanguage = '', fromShortcut = false, contextOverride = null, executablePathOverride = '' } = {}) => {
    const trimmedText = text.trim()
    if (!trimmedText && !image) return

    setLoading(true)
    setResult(null)

    try {
      const attempts = fromShortcut ? 6 : image ? 4 : 2
      const analysisContext = image
        ? buildAnalyzerContext({
          shortcutContext: contextOverride || shortcutContext,
          selectedExecutablePath: executablePathOverride || selectedExecutablePath,
          selectedLogPath,
          typedNote: trimmedText,
        })
        : ''
      const data = await runAnalysisWithRetry(
        () => (
          image
            ? analyzeErrorImage(image.dataUrl, selectedLanguage, analysisContext)
            : analyzeError(trimmedText, selectedLanguage)
        ),
        { attempts },
      )

      const inferredExecutablePath = extractExecutablePath(`${data?.extractedText || ''}\n${data?.errorMessage || ''}`)
      let resolvedExecutablePath = String(executablePathOverride || selectedExecutablePath || inferredExecutablePath || '').trim()
      if (!resolvedExecutablePath) {
        const resolvedByHint = await tryResolveExecutablePath(contextOverride || shortcutContext)
        resolvedExecutablePath = String(resolvedByHint.path || '').trim()
      }
      if (!selectedExecutablePath && inferredExecutablePath) {
        setSelectedExecutablePath(inferredExecutablePath)
      }

      const enrichedData = {
        ...data,
        targetExecutablePath: resolvedExecutablePath || data.targetExecutablePath || '',
        targetLogPath: selectedLogPath,
        shortcutContext: contextOverride || shortcutContext || null,
      }

      setResult(enrichedData)
      prependHistoryEntry(enrichedData)
      setCurrentAnalysis(enrichedData)
      const shouldAutoStartDllGuidedFix = Boolean(
        fromShortcut
        && image
        && isPackagedDesktopApp()
        && enrichedData.targetExecutablePath
        && DLL_REPAIR_PATTERN.test(`${enrichedData.errorMessage || ''}\n${enrichedData.explanation || ''}\n${enrichedData.fix || ''}`)
      )

      if (shouldAutoStartDllGuidedFix) {
        showNotification('Shortcut capture matched a DLL issue. Guided Fix is now running the full automatic DLL repair flow.')
        navigate('/autofix', {
          state: {
            autoRun: true,
            preferredFixMode: 'instant_dll',
          },
        })
        return
      }

      showNotification(image ? 'Screenshot analyzed and saved to backend.' : 'Issue analysis saved to backend.')
    } catch (error) {
      const fallbackText = trimmedText || 'Pasted screenshot could not be analyzed.'
      const friendlyReason = sanitizeFailureReason(error.message || '')
      const fallback = buildLocalFallback(fallbackText, selectedLanguage, image ? 'image' : 'text', friendlyReason)
      const enrichedFallback = {
        ...fallback,
        targetExecutablePath: String(executablePathOverride || selectedExecutablePath || '').trim(),
        targetLogPath: selectedLogPath,
        shortcutContext: contextOverride || shortcutContext || null,
      }
      setResult(enrichedFallback)
      prependHistoryEntry(enrichedFallback)
      setCurrentAnalysis(enrichedFallback)
      showNotification(friendlyReason || 'Backend unavailable. Showing local fallback.', 'error')
    } finally {
      setLoading(false)
    }
  }, [navigate, prependHistoryEntry, selectedExecutablePath, selectedLogPath, setCurrentAnalysis, shortcutContext, showNotification, tryResolveExecutablePath])

  useEffect(() => {
    const shortcutCapture = location.state?.shortcutCapture
    if (!shortcutCapture?.dataUrl) return
    const captureToken = shortcutCapture.requestedAt || shortcutCapture.dataUrl
    if (consumedShortcutRef.current === captureToken) return
    consumedShortcutRef.current = captureToken

    const importedImage = {
      dataUrl: shortcutCapture.dataUrl,
      name: shortcutCapture.name || 'Shortcut screenshot',
      mimeType: shortcutCapture.mimeType || 'image/png',
    }
      const importedContext = normalizeShortcutContext(shortcutCapture)

      setPastedImage(importedImage)
      setShortcutContext(importedContext)
      if (importedContext.processPath) {
        setSelectedExecutablePath(importedContext.processPath)
      }
      showNotification('Shortcut screenshot imported. Analyzer is running now.')
      navigate(location.pathname, { replace: true, state: null })
      void (async () => {
        let executablePathOverride = importedContext.processPath
        let contextForAnalysis = importedContext
        if (!executablePathOverride) {
          const resolved = await tryResolveExecutablePath(importedContext)
          if (resolved.path) {
            executablePathOverride = resolved.path
            contextForAnalysis = {
              ...importedContext,
              processPath: resolved.path,
              processPathSource: resolved.source || importedContext.processPathSource || 'resolver',
            }
          }
        }
        await analyzeIssue({
          text: errorText,
          image: importedImage,
          selectedLanguage: language,
          fromShortcut: true,
          contextOverride: contextForAnalysis,
          executablePathOverride,
        })
      })()
    }, [analyzeIssue, errorText, language, location.pathname, location.state, navigate, showNotification, tryResolveExecutablePath])

  async function handleAnalyze() {
    await analyzeIssue({ text: errorText, image: pastedImage, selectedLanguage: language })
  }

  function copyFix() {
    if (!result?.fix) return
    navigator.clipboard.writeText(result.fix)
    setCopied(true)
    showNotification('Guidance copied to clipboard!')
    window.setTimeout(() => setCopied(false), 2000)
  }

  function sendToGuidedFix(preferredFixMode = 'plan') {
    if (!result) return

    const nextAnalysis = {
      ...result,
      targetExecutablePath: resultTargetExecutablePath,
      preferredFixMode,
    }

    setCurrentAnalysis(nextAnalysis)
    navigate('/autofix', {
      state: {
        autoRun: true,
        preferredFixMode,
      },
    })
  }

  async function handleDependencyAction(item) {
    const action = item?.action
    if (!action?.id) return

    const actionKey = `${item.key}:${action.id}`
    setDependencyActionKey(actionKey)
    try {
      const result = await runAssistantAction('dependency_doctor', action.id, {
        approved: true,
        asAdmin: Boolean(action.requires_admin),
        params: action.params || {},
      })
      showNotification(result.output || `${action.label} was sent to your PC.`, result.status === 'failed' ? 'error' : 'success')
    } catch (error) {
      showNotification(error.message || `Could not start ${action.label}.`, 'error')
    } finally {
      setDependencyActionKey('')
    }
  }

  const severityColor = {
    critical: '#FF4D4D',
    warning: '#FFD166',
    info: '#3B82F6',
    success: '#06D6A0',
  }[result?.severity] || '#8892A4'

  useEffect(() => {
    if (!result) {
      setRepairIntelligence(null)
      setRepairIntelligenceLoading(false)
      setRepairIntelligenceError('')
      setDependencyDoctor(null)
      setDependencyDoctorLoading(false)
      setDependencyDoctorError('')
      return undefined
    }

    const requestId = Date.now()
    intelligenceRequestRef.current = requestId
    setRepairIntelligenceLoading(true)
    setRepairIntelligenceError('')
    setDependencyDoctorLoading(true)
    setDependencyDoctorError('')

    const payload = {
      issueText: result.errorMessage || result.extractedText || '',
      issueExplanation: result.explanation || '',
      exePath: resultTargetExecutablePath,
    }

    void (async () => {
      try {
        const intelligence = await getRepairIntelligence({ ...payload, hours: 36, limit: 6 })
        if (intelligenceRequestRef.current === requestId) {
          setRepairIntelligence(intelligence)
        }
      } catch (error) {
        if (intelligenceRequestRef.current === requestId) {
          setRepairIntelligence(null)
          setRepairIntelligenceError(error.message || 'Could not load Windows evidence.')
        }
      } finally {
        if (intelligenceRequestRef.current === requestId) {
          setRepairIntelligenceLoading(false)
        }
      }
    })()

    void (async () => {
      try {
        const dependencyReport = await getDependencyDoctorReport(payload)
        if (intelligenceRequestRef.current === requestId) {
          setDependencyDoctor(dependencyReport)
        }
      } catch (error) {
        if (intelligenceRequestRef.current === requestId) {
          setDependencyDoctor(null)
          setDependencyDoctorError(error.message || 'Could not load dependency doctor results.')
        }
      } finally {
        if (intelligenceRequestRef.current === requestId) {
          setDependencyDoctorLoading(false)
        }
      }
    })()

    return () => {
      if (intelligenceRequestRef.current === requestId) {
        intelligenceRequestRef.current = 0
      }
    }
  }, [result, resultTargetExecutablePath])

  return (
    <div className="w-full space-y-5 animate-fade-in">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <div className="text-xl font-display font-bold text-[#E8ECF4]">Issue Analyzer</div>
            <div className="group relative">
              <button
                type="button"
                className="flex h-6 w-6 items-center justify-center rounded-full border border-[#00F5D4]/26 bg-[#081118] text-[#00F5D4] shadow-[0_0_0_1px_rgba(0,245,212,0.04)] transition-colors hover:border-[#00F5D4]/44 hover:bg-[#0A171D]"
                aria-label="What Issue Analyzer does"
              >
                <Info size={12} />
              </button>
              <div className="pointer-events-none invisible absolute left-full top-1/2 z-20 ml-3 w-[300px] max-w-[80vw] -translate-y-1/2 rounded-2xl border border-[#1E2433] bg-[#091018] px-3 py-3 text-[10px] font-mono leading-relaxed text-[#B8C4D8] opacity-0 shadow-[0_18px_46px_rgba(0,0,0,0.42)] transition-all duration-150 group-hover:visible group-hover:opacity-100 group-hover:translate-y-[-50%]">
                {analyzerInfoText}
              </div>
            </div>
          </div>
          <div className="mt-1 text-sm text-[#8892A4]">Parse text, screenshots, logs, and app context into a guided diagnosis.</div>
        </div>
      </div>

      <div className="card p-5 space-y-4" onPaste={handlePaste}>
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 mb-1">
              <Terminal size={14} className="text-[#00F5D4]" />
              <span className="text-sm font-display font-semibold text-[#E8ECF4]">Describe the Windows Issue</span>
            </div>
            <div className="text-[11px] text-[#6D7A90]">Paste the issue, then add EXE or log context if needed.</div>
          </div>

          <label className="analyzer-source-select">
            <span className="analyzer-source-label">Analysis source</span>
            <div className="analyzer-source-shell">
              <select
                value={sourceAction}
                onChange={(event) => setSourceAction(event.target.value)}
                className="analyzer-source-input"
                title="Choose how to add analyzer context"
              >
                <option value="manual">Type issue</option>
                <option value="exe">Select EXE</option>
                <option value="log">Select log</option>
                <option value="clear">Clear sources</option>
              </select>
              <ChevronDown size={13} className="text-[#6D7A90]" />
            </div>
          </label>
        </div>

        <div className="flex gap-2 flex-wrap items-center">
          {['Auto', 'Windows', 'Installer', 'Network', 'Performance', 'Drivers', 'Privacy'].map((lang) => (
            <button
              key={lang}
              onClick={() => setLanguage(lang === 'Auto' ? '' : lang)}
              className={`text-[10px] font-mono px-2.5 py-1 rounded border transition-colors ${(lang === 'Auto' && !language) || language === lang
                ? 'border-[#00F5D4]/40 text-[#00F5D4] bg-[#00F5D4]/10'
                : 'border-[#1E2433] text-[#4A5568] hover:border-[#2A3244] hover:text-[#8892A4]'
              }`}
            >
              {lang}
            </button>
          ))}
        </div>

        {(selectedExecutablePath || selectedLogPath) && (
          <div className="flex flex-wrap gap-2">
            {selectedExecutablePath && (
              <div className="inline-flex max-w-full items-center gap-2 rounded-xl border border-[#00F5D4]/22 bg-[#00F5D4]/8 px-3 py-2">
                <FolderOpen size={12} className="text-[#00F5D4] shrink-0" />
                <div className="min-w-0">
                  <div className="text-[9px] font-mono uppercase tracking-[0.18em] text-[#4A5568]">Executable</div>
                  <div className="text-[11px] font-mono text-[#E8ECF4] break-all">{selectedExecutablePath}</div>
                </div>
              </div>
            )}
            {selectedLogPath && (
              <div className="inline-flex max-w-full items-center gap-2 rounded-xl border border-[#4F8CFF]/22 bg-[#4F8CFF]/8 px-3 py-2">
                <FileText size={12} className="text-[#4F8CFF] shrink-0" />
                <div className="min-w-0">
                  <div className="text-[9px] font-mono uppercase tracking-[0.18em] text-[#4A5568]">Log file</div>
                  <div className="text-[11px] font-mono text-[#E8ECF4] break-all">{selectedLogLabel || selectedLogPath}</div>
                </div>
              </div>
            )}
          </div>
        )}

        <div className="relative">
          {showAnimatedExample && (
            <div className="pointer-events-none absolute left-4 right-4 top-4 z-[3] flex max-w-[calc(100%-2rem)] items-center gap-2 overflow-hidden">
              <span className="rounded-full border border-[#1E2433] bg-[#0D1118]/92 px-2 py-1 text-[9px] font-mono uppercase tracking-[0.18em] text-[#00F5D4]">Try</span>
              <span key={exampleIndex} className="composer-example-cycle">
                {ANALYZER_ROTATING_EXAMPLES[exampleIndex]}
              </span>
            </div>
          )}
          <textarea
            value={errorText}
            onFocus={() => setInputFocused(true)}
            onBlur={() => setInputFocused(false)}
            onChange={(event) => setErrorText(event.target.value)}
            onPaste={handlePaste}
            placeholder={issueInputPlaceholder}
            rows={6}
            className={`relative z-[2] w-full bg-[#0A0C10] border border-[#1E2433] rounded-lg px-4 text-xs font-mono text-[#E8ECF4] placeholder-[#4A5568] outline-none focus:border-[#00F5D4]/40 resize-none transition-colors leading-relaxed ${
              showAnimatedExample ? 'pb-3 pt-12' : 'py-3'
            }`}
          />
        </div>

        {pastedImage && (
          <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-3 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-[10px] font-mono text-[#00F5D4]">
                <ImagePlus size={12} /> SCREENSHOT READY FOR ANALYSIS
              </div>
              <button
                onClick={clearPastedImage}
                className="inline-flex items-center gap-1 text-[10px] font-mono text-[#4A5568] hover:text-[#FF4D4D] transition-colors"
              >
                <Trash2 size={11} /> Remove
              </button>
            </div>
            <img
              src={pastedImage.dataUrl}
              alt="Pasted screenshot"
              className="max-h-64 w-full object-contain rounded border border-[#1E2433] bg-[#05070A]"
            />
            <div className="text-[10px] font-mono text-[#8892A4]">
              Ctrl+V support is active here. You can keep a short typed note above too, and the backend will combine it with the screenshot analysis.
            </div>
            {shortcutContext && (
              <div className="rounded-lg border border-[#1E2433] bg-[#05070A] p-3 space-y-2">
                <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">WINDOW CONTEXT</div>
                {shortcutContext.windowTitle && (
                  <div className="text-[11px] font-mono text-[#E8ECF4] break-words">
                    <span className="text-[#4A5568]">Title:</span> {shortcutContext.windowTitle}
                  </div>
                )}
                {shortcutContext.processName && (
                  <div className="text-[11px] font-mono text-[#E8ECF4] break-words">
                    <span className="text-[#4A5568]">Process:</span> {shortcutContext.processName}
                    {shortcutContext.processId ? ` (PID ${shortcutContext.processId})` : ''}
                  </div>
                )}
                {shortcutContext.processPath && (
                  <div className="text-[11px] font-mono text-[#E8ECF4] break-all">
                    <span className="text-[#4A5568]">Path:</span> {shortcutContext.processPath}
                  </div>
                )}
                {shortcutContext.processPathSource && (
                  <div className="text-[11px] font-mono text-[#E8ECF4] break-words">
                    <span className="text-[#4A5568]">Path source:</span> {shortcutContext.processPathSource}
                  </div>
                )}
                {shortcutContext.workingSetMb && (
                  <div className="text-[11px] font-mono text-[#E8ECF4] break-words">
                    <span className="text-[#4A5568]">Memory:</span> {shortcutContext.workingSetMb} MB working set
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        <div className="rounded-2xl border border-[#1E2433] bg-[#0A0C10] px-3 py-3">
          <div className="flex items-center justify-between gap-3 mb-2">
            <div className="text-[10px] text-[#4A5568] font-mono tracking-[0.18em] uppercase">Quick examples</div>
            <div className="text-[10px] font-mono text-[#4A5568]">Tap one to prefill the box</div>
          </div>
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-4">
            {EXAMPLE_ERRORS.map((example) => (
              <button
                key={example}
                onClick={() => setErrorText(example)}
                className="min-w-0 text-left text-[10px] font-mono px-2.5 py-2 rounded-lg border border-[#1E2433] text-[#6D7A90] hover:text-[#B7FFF5] hover:border-[#00F5D4]/25 hover:bg-[#00F5D4]/6 transition-colors truncate"
              >
                {example}
              </button>
            ))}
          </div>
        </div>

        <button
          onClick={handleAnalyze}
          disabled={(!errorText.trim() && !pastedImage) || loading}
          className="flex items-center gap-2 px-5 py-2.5 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/30 text-[#00F5D4] text-sm font-mono font-medium hover:bg-[#00F5D4]/20 disabled:opacity-40 disabled:cursor-not-allowed transition-all glow-cyan"
        >
          {loading
            ? <><Loader2 size={14} className="animate-spin" /> Analyzing<span className="loading-dots"><span>.</span><span>.</span><span>.</span></span></>
            : <><Search size={14} /> Analyze Issue</>
          }
        </button>

        {loading && (
          <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-4 space-y-3 animate-slide-up">
            <div className="flex items-center gap-2 text-[10px] font-mono text-[#00F5D4]">
              <Loader2 size={12} className="animate-spin" />
              ANALYSIS IN PROGRESS
            </div>
            <div className="grid gap-2">
              {ANALYSIS_STAGES.map((label, index) => {
                const active = index === analysisStage
                const completed = index < analysisStage
                return (
                  <div
                    key={label}
                    className={`rounded-lg border px-3 py-2 text-[11px] transition-colors ${
                      completed
                        ? 'border-[#06D6A0]/25 bg-[#06D6A0]/8 text-[#9BF1D0]'
                        : active
                          ? 'border-[#00F5D4]/25 bg-[#00F5D4]/8 text-[#B7FFF5]'
                          : 'border-[#1E2433] bg-[#0D1118] text-[#4A5568]'
                    }`}
                  >
                    {completed ? 'Done' : active ? 'Working' : 'Queued'} | {label}
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </div>

      {result && (
        <div className="space-y-3 animate-slide-up">
          <div className="card p-4 flex items-center justify-between" style={{ borderColor: `${severityColor}30`, boxShadow: `0 0 20px ${severityColor}08` }}>
            <div className="flex items-center gap-3">
              <SeverityBadge severity={result.severity} size="md" />
              <span className="text-xs text-[#8892A4] font-mono">{result.language}</span>
            </div>
            <div className="text-[10px] font-mono text-[#4A5568]">MATCH CONFIDENCE: {result.confidence || 0}%</div>
          </div>

          {result.source === 'image' && result.extractedText && (
            <div className="card p-4">
              <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">EXTRACTED FROM SCREENSHOT</div>
              <pre className="text-xs font-mono text-[#E8ECF4] bg-[#0A0C10] rounded-lg p-4 overflow-x-auto leading-relaxed whitespace-pre-wrap border border-[#1E2433]">
                {result.extractedText}
              </pre>
            </div>
          )}

          <div className="card p-4">
            <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">WHAT IT LOOKS LIKE</div>
            <p className="text-sm text-[#E8ECF4] leading-relaxed">{result.explanation}</p>
          </div>

          {result.causes?.length > 0 && (
            <div className="card p-4">
              <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">LIKELY CAUSES</div>
              <ul className="space-y-2">
                {result.causes.map((cause, index) => (
                  <li key={index} className="flex items-start gap-2 text-xs text-[#8892A4]">
                    <ChevronRight size={12} className="text-[#00F5D4] mt-0.5 flex-shrink-0" />
                    {cause}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {result.resources?.length > 0 && (
            <div className="card p-4">
              <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">SAFE LINKS & DOWNLOAD SOURCES</div>
              <div className="space-y-2">
                {result.resources.map((resource, index) => (
                  <a
                    key={`${resource.url}-${index}`}
                    href={resource.url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-start justify-between gap-3 rounded-lg border border-[#1E2433] bg-[#0A0C10] px-3 py-3 hover:border-[#00F5D4]/30 transition-colors"
                  >
                    <div className="min-w-0">
                      <div className="text-xs text-[#E8ECF4] leading-relaxed break-words">{resource.label}</div>
                      <div className="text-[10px] font-mono text-[#4A5568] mt-1 break-all">{resource.url}</div>
                    </div>
                    <div className="flex items-center gap-2 flex-shrink-0">
                      <span className={`text-[10px] font-mono px-2 py-1 rounded border ${
                        resource.kind === 'official'
                          ? 'border-[#00F5D4]/30 text-[#00F5D4] bg-[#00F5D4]/10'
                          : 'border-[#FFD166]/30 text-[#FFD166] bg-[#FFD166]/10'
                      }`}>
                        {resource.kind || 'link'}
                      </span>
                      <ExternalLink size={12} className="text-[#8892A4]" />
                    </div>
                  </a>
                ))}
              </div>
            </div>
          )}

          {(repairIntelligenceLoading || repairIntelligence || repairIntelligenceError) && (
            <div className="card p-4 space-y-4">
              <div className="flex items-center justify-between gap-3">
                <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">SYSTEM EVIDENCE</div>
                {repairIntelligenceLoading && (
                  <div className="inline-flex items-center gap-2 text-[10px] font-mono text-[#4A5568]">
                    <Loader2 size={11} className="animate-spin" />
                    Reading Event Viewer + Reliability Monitor
                  </div>
                )}
              </div>

              {repairIntelligence?.summary && (
                <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] px-3 py-3 text-xs text-[#E8ECF4] leading-relaxed">
                  {repairIntelligence.summary}
                </div>
              )}

              {repairIntelligenceError && (
                <div className="text-xs font-mono text-[#FF4D4D]">{repairIntelligenceError}</div>
              )}

              {repairIntelligence && (
                <div className="grid gap-3 md:grid-cols-3">
                  <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-3 space-y-2">
                    <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">EVENT VIEWER</div>
                    {repairIntelligence.event_viewer?.length > 0 ? repairIntelligence.event_viewer.map((entry, index) => (
                      <div key={`${entry.timestamp}-${entry.event_id}-${index}`} className="rounded-lg border border-[#1E2433] bg-[#05070A] p-2.5">
                        <div className="text-[11px] text-[#E8ECF4] break-words">{entry.provider || entry.log_name || 'Event'}</div>
                        <div className="text-[10px] font-mono text-[#4A5568] mt-1">
                          {entry.level || 'signal'} • event {entry.event_id || 'n/a'}
                        </div>
                        <div className="text-[11px] text-[#AAB4C5] mt-2 leading-relaxed">{entry.message}</div>
                      </div>
                    )) : (
                      <div className="text-[11px] font-mono text-[#4A5568]">No recent Event Viewer signals matched this issue strongly.</div>
                    )}
                  </div>

                  <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-3 space-y-2">
                    <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">RELIABILITY MONITOR</div>
                    {repairIntelligence.reliability?.length > 0 ? repairIntelligence.reliability.map((entry, index) => (
                      <div key={`${entry.timestamp}-${entry.event_id}-${index}`} className="rounded-lg border border-[#1E2433] bg-[#05070A] p-2.5">
                        <div className="text-[11px] text-[#E8ECF4] break-words">{entry.product || entry.provider || 'Reliability signal'}</div>
                        <div className="text-[10px] font-mono text-[#4A5568] mt-1">{entry.event_id || 'event'} • {entry.timestamp ? new Date(entry.timestamp).toLocaleString() : 'recent'}</div>
                        <div className="text-[11px] text-[#AAB4C5] mt-2 leading-relaxed">{entry.message}</div>
                      </div>
                    )) : (
                      <div className="text-[11px] font-mono text-[#4A5568]">No recent Reliability Monitor record matched this issue strongly.</div>
                    )}
                  </div>

                  <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-3 space-y-2">
                    <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">RECENT CHANGES</div>
                    {repairIntelligence.recent_changes?.length > 0 ? repairIntelligence.recent_changes.map((entry, index) => (
                      <div key={`${entry.kind}-${entry.installed_on}-${index}`} className="rounded-lg border border-[#1E2433] bg-[#05070A] p-2.5">
                        <div className="text-[11px] text-[#E8ECF4] break-words">{entry.title || entry.kind}</div>
                        <div className="text-[10px] font-mono text-[#4A5568] mt-1">{entry.kind} • {entry.installed_on ? new Date(entry.installed_on).toLocaleString() : 'recent'}</div>
                        <div className="text-[11px] text-[#AAB4C5] mt-2 leading-relaxed">{entry.description || entry.detail || 'Recent change detected.'}</div>
                      </div>
                    )) : (
                      <div className="text-[11px] font-mono text-[#4A5568]">No recent update or installer event stood out.</div>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {(dependencyDoctorLoading || dependencyDoctor || dependencyDoctorError) && (
            <div className="card p-4 space-y-4">
              <div className="flex items-center justify-between gap-3">
                <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">DEPENDENCY DOCTOR</div>
                {dependencyDoctorLoading && (
                  <div className="inline-flex items-center gap-2 text-[10px] font-mono text-[#4A5568]">
                    <Loader2 size={11} className="animate-spin" />
                    Checking runtimes and app prerequisites
                  </div>
                )}
              </div>

              {dependencyDoctor?.summary && (
                <div className="rounded-lg border border-[#1E2433] bg-[#0A0C10] px-3 py-3 text-xs text-[#E8ECF4] leading-relaxed">
                  {dependencyDoctor.summary}
                </div>
              )}

              {dependencyDoctorError && (
                <div className="text-xs font-mono text-[#FF4D4D]">{dependencyDoctorError}</div>
              )}

              {dependencyDoctor?.matches?.length > 0 && (
                <div className="space-y-3">
                  {dependencyDoctor.matches.map((item) => {
                    const actionKey = `${item.key}:${item.action?.id || ''}`
                    const busy = dependencyActionKey === actionKey
                    return (
                      <div key={item.key} className="rounded-lg border border-[#1E2433] bg-[#0A0C10] p-3 space-y-3">
                        <div className="flex items-center justify-between gap-3 flex-wrap">
                          <div>
                            <div className="text-sm text-[#E8ECF4]">{item.label}</div>
                            <div className="text-[10px] font-mono text-[#4A5568] mt-1">
                              {item.status} • confidence {item.confidence || 0}%
                            </div>
                          </div>
                          {item.action?.id && (
                            <button
                              onClick={() => handleDependencyAction(item)}
                              disabled={busy}
                              className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/25 text-[#00F5D4] text-[11px] font-mono hover:bg-[#00F5D4]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                            >
                              {busy ? <Loader2 size={11} className="animate-spin" /> : <Play size={11} />}
                              {busy ? 'Running…' : item.action.label || 'Run suggested action'}
                            </button>
                          )}
                        </div>

                        <div className="text-xs text-[#AAB4C5] leading-relaxed">{item.reason}</div>

                        {item.installed_detail && (
                          <div className="text-[11px] font-mono text-[#7BE3C2]">{item.installed_detail}</div>
                        )}

                        {item.notes?.length > 0 && (
                          <ul className="space-y-2">
                            {item.notes.map((note, index) => (
                              <li key={`${item.key}-note-${index}`} className="flex items-start gap-2 text-xs text-[#8892A4]">
                                <ChevronRight size={12} className="text-[#00F5D4] mt-0.5 flex-shrink-0" />
                                {note}
                              </li>
                            ))}
                          </ul>
                        )}

                        {item.links?.length > 0 && (
                          <div className="flex flex-wrap gap-2">
                            {item.links.map((link, index) => (
                              <a
                                key={`${item.key}-${link.url}-${index}`}
                                href={link.url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[#1E2433] bg-[#05070A] text-[10px] font-mono text-[#AAB4C5] hover:border-[#00F5D4]/25 hover:text-[#E8ECF4] transition-colors"
                              >
                                <ExternalLink size={11} />
                                {link.label}
                              </a>
                            ))}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )}

          <div className="card p-4">
            <div className="flex items-center justify-between mb-3">
              <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">RECOMMENDED NEXT STEP</div>
              <button onClick={copyFix} className="flex items-center gap-1 text-[10px] font-mono text-[#4A5568] hover:text-[#00F5D4] transition-colors">
                {copied ? <CheckCheck size={11} /> : <Copy size={11} />}
                {copied ? 'Copied!' : 'Copy'}
              </button>
            </div>
            <pre className="text-xs font-mono text-[#06D6A0] bg-[#0A0C10] rounded-lg p-4 overflow-x-auto leading-relaxed whitespace-pre-wrap border border-[#1E2433]">
              {result.fix}
            </pre>
          </div>

          <div className="card p-4 space-y-3">
            <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">CHOOSE A FIX PATH</div>
            <div className="grid gap-3 md:grid-cols-2">
              <button
                onClick={() => sendToGuidedFix('plan')}
                className="group text-left rounded-xl border border-[#1E2433] bg-[#0A0C10] px-4 py-4 transition-all hover:border-[#06D6A0]/35 hover:bg-[#0D131A] cursor-pointer"
              >
                <div className="flex items-center gap-2 text-sm font-display font-semibold text-[#E8ECF4]">
                  <Wrench size={15} className="text-[#06D6A0]" />
                  Best Guided Fix
                </div>
                <div className="mt-2 text-xs text-[#AAB4C5] leading-relaxed">
                  Open Guided Fix, sort the safest matching steps first, and start applying the auto-runnable path step by step.
                </div>
                <div className="mt-3 text-[10px] font-mono text-[#4A5568] group-hover:text-[#06D6A0] transition-colors">
                  Click to send this diagnosis into Guided Fix
                </div>
              </button>

              {resultLooksLikeDllRepair && (
                <button
                  onClick={() => sendToGuidedFix('local_dll')}
                  className="group text-left rounded-xl border border-[#1E2433] bg-[#0A0C10] px-4 py-4 transition-all hover:border-[#4F8CFF]/35 hover:bg-[#0D131A] cursor-pointer"
                >
                  <div className="flex items-center gap-2 text-sm font-display font-semibold text-[#E8ECF4]">
                    <Play size={15} className="text-[#4F8CFF]" />
                    Local DLL Candidate Repair
                  </div>
                  <div className="mt-2 text-xs text-[#AAB4C5] leading-relaxed">
                    Test DLL candidates beside the EXE, relaunch the program, and keep the first version that clears the same error.
                  </div>
                  <div className="mt-3 text-[10px] font-mono text-[#4A5568] group-hover:text-[#4F8CFF] transition-colors">
                    {resultTargetExecutablePath
                      ? 'Click to jump into Guided Fix and start the DLL path'
                      : 'Click to jump into Guided Fix and choose the EXE there first'}
                  </div>
                </button>
              )}
            </div>

            {resultLooksLikeDllRepair && result.resources?.length > 0 && (
              <button
                onClick={() => sendToGuidedFix('instant_dll')}
                className="group w-full text-left rounded-xl border border-[#1E2433] bg-[#0A0C10] px-4 py-4 transition-all hover:border-[#FFD166]/35 hover:bg-[#0D131A] cursor-pointer"
              >
                <div className="flex items-center gap-2 text-sm font-display font-semibold text-[#E8ECF4]">
                  <ExternalLink size={15} className="text-[#FFD166]" />
                  Instant DLL Autofix
                </div>
                <div className="mt-2 text-xs text-[#AAB4C5] leading-relaxed">
                  Start the one-trigger DLL flow: use DLL-files first, let Selenium retrieve the best candidate automatically, then let Guided Fix deploy it beside the EXE and test the launch.
                </div>
                <div className="mt-3 text-[10px] font-mono text-[#4A5568] group-hover:text-[#FFD166] transition-colors">
                  Ctrl+U can start this full path automatically when the EXE path is resolved
                </div>
              </button>
            )}

            {resultTargetExecutablePath && (
              <div className="rounded-xl border border-[#1E2433] bg-[#0A0F16] p-3 text-[11px] font-mono text-[#AAB4C5] break-all">
                <span className="text-[#4A5568]">Resolved EXE:</span> {resultTargetExecutablePath}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
