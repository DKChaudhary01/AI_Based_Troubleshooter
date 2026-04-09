const BASE_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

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
  }
}

async function request(path, options = {}) {
  let response

  try {
    response = await fetch(`${BASE_URL}${path}`, {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    })
  } catch (error) {
    throw new Error('Backend unavailable. Please relaunch Ctrl + You backend and try again.')
  }

  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(payload.detail || payload.message || `HTTP ${response.status}`)
  }

  return payload
}

export async function getHealth() {
  return request('/health')
}

export async function getAssistantStatus() {
  return request('/assistant/status')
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

export async function askAssistant(question, context = '') {
  return request('/ask', {
    method: 'POST',
    body: JSON.stringify({ question, context }),
  })
}

export async function chatWithAssistant(message, context = '') {
  return request('/assistant/chat', {
    method: 'POST',
    body: JSON.stringify({ message, context }),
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

export async function getFixPlan(analysis) {
  const payload = analysis?.id
    ? { analysis_id: analysis.id }
    : {
        error_message: analysis?.errorMessage || '',
        language: analysis?.language || '',
        severity: analysis?.severity || '',
      }

  return request('/fix-plan', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function applyFix(analysis) {
  const payload = analysis?.id
    ? { analysis_id: analysis.id }
    : {
        error_message: analysis?.errorMessage || '',
        language: analysis?.language || '',
        severity: analysis?.severity || '',
      }

  return request('/apply-fix', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
