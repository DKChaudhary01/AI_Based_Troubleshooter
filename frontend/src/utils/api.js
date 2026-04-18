const BASE_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'
let tauriInvokePromise = null

function normalizeAnalysis(item) {
  return {
    id: item.id,
    timestamp: item.timestamp,
    errorMessage: item.error_message ?? item.errorMessage,
    language: item.language,
    severity: item.severity,
    explanation: item.explanation,
    fix: item.fix,
    causes: item.causes ?? [],
    confidence: item.confidence ?? 0,
    resources: item.resources ?? [],
    source: item.source ?? 'text',
    extractedText: item.extracted_text ?? item.extractedText ?? '',
    targetExecutablePath: item.target_executable_path ?? item.targetExecutablePath ?? '',
    shortcutContext: item.shortcut_context ?? item.shortcutContext ?? null,
    preferredFixMode: item.preferred_fix_mode ?? item.preferredFixMode ?? '',
  }
}

function normalizeFixStep(step) {
  return {
    id: step.id,
    label: step.label,
    desc: step.desc,
    risk: step.risk,
    duration: step.duration,
    kind: step.kind ?? 'info',
    actionId: step.action_id ?? step.actionId ?? null,
    params: step.params ?? {},
    action: step.action ?? null,
    autoRun: Boolean(step.auto_run ?? step.autoRun),
    status: step.status ?? 'pending',
    output: step.output ?? '',
  }
}

function normalizeFixPlanPayload(data) {
  return {
    analysisId: data.analysis_id ?? data.analysisId ?? null,
    issueSignature: data.issue_signature ?? data.issueSignature ?? 'general_support',
    status: data.status ?? 'ready',
    durationSeconds: data.duration_seconds ?? data.durationSeconds ?? 0,
    executedSteps: data.executed_steps ?? data.executedSteps ?? 0,
    pendingSteps: data.pending_steps ?? data.pendingSteps ?? 0,
    steps: (data.steps ?? []).map(normalizeFixStep),
  }
}

function isPackagedDesktopApp() {
  return typeof window !== 'undefined' && ('__TAURI__' in window || '__TAURI_INTERNALS__' in window || '__TAURI_IPC__' in window)
}

async function getTauriInvoke() {
  if (!tauriInvokePromise) {
    tauriInvokePromise = import('@tauri-apps/api/tauri')
  }
  return tauriInvokePromise
}

async function packagedRequest(path, options = {}) {
  const { invoke } = await getTauriInvoke()
  const method = options.method || 'GET'
  let body = null

  if (options.body != null) {
    try {
      body = JSON.parse(options.body)
    } catch {
      body = { value: String(options.body) }
    }
  }

  try {
    return await invoke('backend_request', { path, method, body })
  } catch (error) {
    if (typeof error === 'string' && error.trim()) {
      throw new Error(error)
    }
    throw new Error('Backend is starting or unavailable. Wait a few seconds, then retry or press refresh.')
  }
}

async function httpRequest(path, options = {}) {
  let response

  try {
    response = await fetch(`${BASE_URL}${path}`, {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    })
  } catch {
    throw new Error('Backend unavailable. Please relaunch Ctrl + You backend and try again.')
  }

  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(payload.detail || payload.message || `HTTP ${response.status}`)
  }

  return payload
}

function isTransportError(error) {
  const message = String(error?.message || error || '').toLowerCase()
  return (
    message.includes('backend unavailable')
    || message.includes('failed to fetch')
    || message.includes('networkerror')
    || message.includes('load failed')
    || message.includes('fetch')
  )
}

async function request(path, options = {}) {
  if (!isPackagedDesktopApp()) {
    return httpRequest(path, options)
  }

  try {
    return await httpRequest(path, options)
  } catch (httpError) {
    if (!isTransportError(httpError)) {
      throw httpError
    }

    try {
      return await packagedRequest(path, options)
    } catch (packagedError) {
      throw packagedError
    }
  }
}

export async function getHealth() {
  return request('/health')
}

export async function getAssistantStatus(provider = 'auto') {
  const params = new URLSearchParams()
  params.set('provider', provider || 'auto')
  return request(`/assistant/status?${params.toString()}`)
}

export async function getAutoStartStatus() {
  return request('/app/autostart')
}

export async function setAutoStartEnabled(enabled) {
  return request('/app/autostart', {
    method: 'POST',
    body: JSON.stringify({ enabled }),
  })
}

export async function getDownloadAutomationPolicy() {
  return request('/download-automation/policy')
}

export async function resolveExecutablePathFromHints({
  processName = '',
  windowTitle = '',
  note = '',
} = {}) {
  return request('/app/resolve-executable', {
    method: 'POST',
    body: JSON.stringify({
      process_name: processName,
      window_title: windowTitle,
      note,
    }),
  })
}

export async function setDownloadAutomationPolicy(policy) {
  return request('/download-automation/policy', {
    method: 'POST',
    body: JSON.stringify(policy || {}),
  })
}

export async function analyzeError(errorMessage, language = '') {
  const data = await request('/analyze-error', {
    method: 'POST',
    body: JSON.stringify({ error_message: errorMessage, language }),
  })

  return normalizeAnalysis(data)
}

export async function analyzeErrorImage(imageData, language = '', context = '') {
  const data = await request('/analyze-image', {
    method: 'POST',
    body: JSON.stringify({ image_data: imageData, language, context }),
  })

  return normalizeAnalysis(data)
}

export async function getHistory({ limit = 100, severity = '', search = '' } = {}) {
  const params = new URLSearchParams()
  params.set('limit', String(limit))
  if (severity) params.set('severity', severity)
  if (search) params.set('search', search)

  const data = await request(`/history?${params.toString()}`)
  return data.items.map(normalizeAnalysis)
}

export async function deleteHistoryEntry(id) {
  return request(`/history/${id}`, { method: 'DELETE' })
}

export async function clearHistory() {
  return request('/history', { method: 'DELETE' })
}

export async function getDashboard() {
  const data = await request('/dashboard')
  return {
    ...data,
    recentErrors: (data.recent_errors || []).map(normalizeAnalysis),
  }
}

export async function getSystemInfo() {
  return request('/system-info')
}

export async function getSystemInfoSection(section) {
  const normalized = String(section || '').trim().toLowerCase()
  if (!normalized) {
    throw new Error('A system information section is required.')
  }
  return request(`/system-info/${normalized}`)
}

export async function getRuntimeVersionOptions(runtimeKey, { currentVersion = '', family = '' } = {}) {
  const normalized = String(runtimeKey || '').trim().toLowerCase()
  if (!normalized) {
    throw new Error('A runtime key is required.')
  }
  const params = new URLSearchParams()
  if (currentVersion) params.set('current_version', currentVersion)
  if (family) params.set('family', family)
  const query = params.toString()
  return request(`/system-info/runtime-options/${encodeURIComponent(normalized)}${query ? `?${query}` : ''}`)
}

export async function getOptimizerOverview() {
  return request('/optimizer/overview')
}

export async function runOptimizerTasks({
  runJunkCleanup = false,
  processIds = [],
  registryEntryIds = [],
} = {}) {
  return request('/optimizer/run', {
    method: 'POST',
    body: JSON.stringify({
      run_junk_cleanup: Boolean(runJunkCleanup),
      process_ids: processIds,
      registry_entry_ids: registryEntryIds,
    }),
  })
}

export async function askAssistant(question, context = '') {
  return request('/ask', {
    method: 'POST',
    body: JSON.stringify({ question, context }),
  })
}

export async function chatWithAssistant(message, context = '', { preferGemini = false, provider = 'auto' } = {}) {
  return request('/assistant/chat', {
    method: 'POST',
    body: JSON.stringify({ message, context, prefer_gemini: preferGemini, provider }),
  })
}

export async function getAssistantVisionContext(imageData, language = '', context = '', provider = 'auto') {
  return request('/assistant/vision-context', {
    method: 'POST',
    body: JSON.stringify({ image_data: imageData, language, context, provider }),
  })
}

export async function transcribeAssistantAudio(audioData, { provider = 'auto' } = {}) {
  return request('/assistant/transcribe', {
    method: 'POST',
    body: JSON.stringify({ audio_data: audioData, provider }),
  })
}

export async function synthesizeAssistantSpeech(text, { provider = 'auto', voiceProfile = 'neutral' } = {}) {
  return request('/assistant/speak', {
    method: 'POST',
    body: JSON.stringify({ text, provider, voice_profile: voiceProfile }),
  })
}

export async function runAssistantAction(issueSignature, actionId, { approved = true, asAdmin = false, params = {} } = {}) {
  return request('/assistant/run', {
    method: 'POST',
    body: JSON.stringify({ issue_signature: issueSignature, action_id: actionId, approved, as_admin: asAdmin, params }),
  })
}

export async function submitAssistantFeedback(issueSignature, actionId, worked, params = {}) {
  return request('/assistant/feedback', {
    method: 'POST',
    body: JSON.stringify({ issue_signature: issueSignature, action_id: actionId, worked, params }),
  })
}

export async function submitAssistantResponseFeedback(issueSignature, issueText, responseText, worked, actionKeys = []) {
  return request('/assistant/response-feedback', {
    method: 'POST',
    body: JSON.stringify({
      issue_signature: issueSignature,
      issue_text: issueText,
      response_text: responseText,
      worked,
      action_keys: actionKeys,
    }),
  })
}

export async function getFixPlan(analysis) {
  const payload = analysis?.id
    ? { analysis_id: analysis.id }
    : {
        error_message: analysis?.errorMessage || '',
        language: analysis?.language || '',
        severity: analysis?.severity || '',
      }

  const data = await request('/fix-plan', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return normalizeFixPlanPayload(data)
}

export async function applyFix(analysis) {
  const payload = analysis?.id
    ? { analysis_id: analysis.id }
    : {
        error_message: analysis?.errorMessage || '',
        language: analysis?.language || '',
        severity: analysis?.severity || '',
      }

  const data = await request('/apply-fix', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return normalizeFixPlanPayload(data)
}

export async function runLocalDllRepair({
  exePath,
  issueText = '',
  issueExplanation = '',
  dllName = '',
  candidatePaths = [],
  maxAttempts = null,
} = {}) {
  return request('/guided-fix/local-dll-repair', {
    method: 'POST',
    body: JSON.stringify({
      exe_path: exePath,
      issue_text: issueText,
      issue_explanation: issueExplanation,
      dll_name: dllName,
      candidate_paths: candidatePaths,
      max_attempts: maxAttempts,
    }),
  })
}

export async function runRemoteDllRepair({
  exePath,
  issueText = '',
  issueExplanation = '',
  dllName = '',
  sourceUrls = [],
  maxAttempts = null,
} = {}) {
  return request('/guided-fix/remote-dll-repair', {
    method: 'POST',
    body: JSON.stringify({
      exe_path: exePath,
      issue_text: issueText,
      issue_explanation: issueExplanation,
      dll_name: dllName,
      source_urls: sourceUrls,
      max_attempts: maxAttempts,
    }),
  })
}

export async function runInstantDllAutofix({
  exePath,
  issueText = '',
  issueExplanation = '',
  dllName = '',
  sourceUrls = [],
  maxAttempts = null,
} = {}) {
  return request('/guided-fix/instant-dll-autofix', {
    method: 'POST',
    body: JSON.stringify({
      exe_path: exePath,
      issue_text: issueText,
      issue_explanation: issueExplanation,
      dll_name: dllName,
      source_urls: sourceUrls,
      max_attempts: maxAttempts,
    }),
  })
}

export async function openRemoteDllBrowser({
  sourceUrl,
  issueText = '',
  issueExplanation = '',
  dllName = '',
} = {}) {
  return request('/guided-fix/open-remote-browser', {
    method: 'POST',
    body: JSON.stringify({
      source_url: sourceUrl,
      issue_text: issueText,
      issue_explanation: issueExplanation,
      dll_name: dllName,
    }),
  })
}
