import React, { useState } from 'react'
import { Search, Loader2, Copy, CheckCheck, ChevronRight, Terminal, ImagePlus, Trash2, ExternalLink } from 'lucide-react'
import SeverityBadge from '../components/SeverityBadge'
import { analyzeError, analyzeErrorImage } from '../utils/api'
import { useApp } from '../utils/AppContext'

function buildLocalFallback(errorText, language, source = 'text') {
  return {
    id: -Date.now(),
    timestamp: new Date().toISOString(),
    errorMessage: errorText,
    language: language || 'Windows',
    severity: 'info',
    explanation: 'The backend is unavailable, so this is a local fallback result instead of a persisted server analysis.',
    fix: 'Start the backend and retry the analysis to store a full diagnosis. The assistant panel can still guide you locally when the API returns.',
    causes: ['Backend not running', 'API port not reachable', 'Dependency startup failure'],
    confidence: 20,
    resources: [],
    source,
    extractedText: source === 'image' ? errorText : '',
  }
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Could not read the pasted screenshot.'))
    reader.readAsDataURL(file)
  })
}

const EXAMPLE_ERRORS = [
  'The code execution cannot proceed because VCRUNTIME140.dll was not found.',
  "'java' is not recognized as an internal or external command",
  'Wi-Fi connected but no internet access',
  'This app cannot access your camera',
]

export default function ErrorAnalyzer() {
  const { prependHistoryEntry, showNotification, setCurrentAnalysis } = useApp()
  const [errorText, setErrorText] = useState('')
  const [language, setLanguage] = useState('')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [copied, setCopied] = useState(false)
  const [pastedImage, setPastedImage] = useState(null)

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
  }

  async function handleAnalyze() {
    const trimmedText = errorText.trim()
    if (!trimmedText && !pastedImage) return

    setLoading(true)
    setResult(null)

    try {
      const data = pastedImage
        ? await analyzeErrorImage(pastedImage.dataUrl, language, trimmedText)
        : await analyzeError(trimmedText, language)

      setResult(data)
      prependHistoryEntry(data)
      setCurrentAnalysis(data)
      showNotification(pastedImage ? 'Screenshot analyzed and saved to backend.' : 'Issue analysis saved to backend.')
    } catch (error) {
      const fallbackText = trimmedText || 'Pasted screenshot could not be analyzed.'
      const fallback = buildLocalFallback(fallbackText, language, pastedImage ? 'image' : 'text')
      setResult(fallback)
      prependHistoryEntry(fallback)
      setCurrentAnalysis(fallback)
      showNotification(error.message || 'Backend unavailable. Showing local fallback.', 'error')
    } finally {
      setLoading(false)
    }
  }

  function copyFix() {
    if (!result?.fix) return
    navigator.clipboard.writeText(result.fix)
    setCopied(true)
    showNotification('Guidance copied to clipboard!')
    window.setTimeout(() => setCopied(false), 2000)
  }

  const severityColor = {
    critical: '#FF4D4D',
    warning: '#FFD166',
    info: '#3B82F6',
    success: '#06D6A0',
  }[result?.severity] || '#8892A4'

  return (
    <div className="space-y-5 animate-fade-in max-w-3xl">
      <div className="text-[10px] font-mono text-[#00F5D4]">// ISSUE ANALYZER</div>

      <div className="card p-5 space-y-4" onPaste={handlePaste}>
        <div className="flex items-center gap-2 mb-1">
          <Terminal size={14} className="text-[#00F5D4]" />
          <span className="text-sm font-display font-semibold text-[#E8ECF4]">Describe the Windows Issue</span>
        </div>

        <div className="flex gap-2 flex-wrap">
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

        <textarea
          value={errorText}
          onChange={(event) => setErrorText(event.target.value)}
          onPaste={handlePaste}
          placeholder="Paste the error text here, or press Ctrl+V with a screenshot copied to your clipboard..."
          rows={6}
          className="w-full bg-[#0A0C10] border border-[#1E2433] rounded-lg px-4 py-3 text-xs font-mono text-[#E8ECF4] placeholder-[#4A5568] outline-none focus:border-[#00F5D4]/40 resize-none transition-colors leading-relaxed"
        />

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
          </div>
        )}

        <div>
          <div className="text-[10px] text-[#4A5568] font-mono mb-2">QUICK EXAMPLES -&gt;</div>
          <div className="flex flex-wrap gap-1.5">
            {EXAMPLE_ERRORS.map((example) => (
              <button
                key={example}
                onClick={() => setErrorText(example)}
                className="text-[10px] font-mono px-2 py-1 rounded border border-[#1E2433] text-[#4A5568] hover:text-[#8892A4] hover:border-[#2A3244] transition-colors truncate max-w-[320px]"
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
        </div>
      )}
    </div>
  )
}
