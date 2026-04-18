import React, { useState } from 'react'
import { Clock, Search, Trash2, ChevronDown, ChevronRight, Copy, RefreshCw, ExternalLink, Wrench } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { formatDistanceToNow } from 'date-fns'
import SeverityBadge from '../components/SeverityBadge'
import { useApp } from '../utils/AppContext'

function HistoryRowSkeleton() {
  return (
    <div className="card overflow-hidden animate-pulse">
      <div className="flex items-center gap-3 px-4 py-3">
        <div className="h-3.5 w-3.5 rounded bg-[#121826] flex-shrink-0" />
        <div className="flex-1 min-w-0 space-y-2">
          <div className="h-3 w-4/5 rounded bg-[#121826]" />
          <div className="h-2.5 w-24 rounded bg-[#121826]" />
        </div>
        <div className="h-5 w-12 rounded bg-[#121826]" />
      </div>
    </div>
  )
}

export default function History() {
  const navigate = useNavigate()
  const {
    history,
    historyLoading,
    historyError,
    removeHistoryEntry,
    clearHistory,
    refreshHistory,
    currentAnalysis,
    setCurrentAnalysis,
    showNotification,
  } = useApp()
  const [expanded, setExpanded] = useState(null)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [workingId, setWorkingId] = useState(null)

  const normalizedSearch = search.trim().toLowerCase()
  const filtered = history.filter((item) => {
    if (filter !== 'all' && item.severity !== filter) return false
    if (!normalizedSearch) return true

    const searchableText = [
      item.errorMessage,
      item.explanation,
      item.fix,
      ...(item.causes || []),
    ]
      .join(' ')
      .toLowerCase()

    return searchableText.includes(normalizedSearch)
  })

  function toggleExpand(id) {
    setExpanded((value) => (value === id ? null : id))
  }

  function copyText(text) {
    navigator.clipboard.writeText(text)
    showNotification('Copied to clipboard!')
  }

  function resumeAnalysis(item) {
    setCurrentAnalysis(item)
    showNotification('Saved analysis loaded into Guided Fix and assistant context.')
    navigate('/autofix')
  }

  async function handleDelete(id) {
    setWorkingId(id)
    try {
      await removeHistoryEntry(id)
      showNotification('History entry removed.')
    } catch (error) {
      showNotification(error.message || 'Unable to delete history entry.', 'error')
    } finally {
      setWorkingId(null)
    }
  }

  async function handleClear() {
    setWorkingId('all')
    try {
      await clearHistory()
      showNotification('History cleared.')
    } catch (error) {
      showNotification(error.message || 'Unable to clear history.', 'error')
    } finally {
      setWorkingId(null)
    }
  }

  const counts = {
    all: history.length,
    critical: history.filter((item) => item.severity === 'critical').length,
    warning: history.filter((item) => item.severity === 'warning').length,
    info: history.filter((item) => item.severity === 'info').length,
  }

  return (
    <div className="space-y-5 animate-fade-in max-w-3xl">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="text-[10px] font-mono text-[#00F5D4]">// ANALYSIS HISTORY</div>
        <div className="flex items-center gap-2">
          <button
            onClick={refreshHistory}
            className="text-[10px] font-mono px-2.5 py-1.5 rounded border border-[#1E2433] text-[#4A5568] hover:border-[#2A3244] hover:text-[#8892A4] transition-colors"
          >
            <span className="inline-flex items-center gap-1"><RefreshCw size={10} /> Refresh</span>
          </button>
          <button
            onClick={handleClear}
            disabled={history.length === 0 || workingId === 'all'}
            className="text-[10px] font-mono px-2.5 py-1.5 rounded border border-[#FF4D4D]/20 text-[#FF4D4D] hover:bg-[#FF4D4D]/10 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            Clear All
          </button>
        </div>
      </div>

      <div className="flex items-center gap-3 flex-wrap">
        <div className="relative flex-1 min-w-[200px]">
          <Search size={12} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#4A5568]" />
          <input
            type="text"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search saved diagnoses..."
            className="w-full bg-[#13161E] border border-[#1E2433] rounded-lg pl-8 pr-4 py-2 text-xs font-mono text-[#E8ECF4] placeholder-[#4A5568] outline-none focus:border-[#00F5D4]/40 transition-colors"
          />
        </div>

        <div className="flex gap-1">
          {['all', 'critical', 'warning', 'info'].map((value) => (
            <button
              key={value}
              onClick={() => setFilter(value)}
              className={`text-[10px] font-mono px-2.5 py-1.5 rounded border transition-colors ${filter === value
                ? 'border-[#00F5D4]/40 text-[#00F5D4] bg-[#00F5D4]/10'
                : 'border-[#1E2433] text-[#4A5568] hover:border-[#2A3244]'
              }`}
            >
              {value} ({counts[value]})
            </button>
          ))}
        </div>
      </div>

      {historyError && (
        <div className="card px-4 py-3 text-xs font-mono text-[#FF4D4D] border-[#FF4D4D]/20">
          {historyError}
        </div>
      )}

      {historyLoading && history.length === 0 ? (
        <div className="space-y-2">
          <HistoryRowSkeleton />
          <HistoryRowSkeleton />
          <HistoryRowSkeleton />
          <HistoryRowSkeleton />
        </div>
      ) : filtered.length === 0 ? (
        <div className="card p-10 text-center">
          <Clock size={24} className="text-[#4A5568] mx-auto mb-3" />
          <div className="text-sm text-[#4A5568] font-mono">No entries found.</div>
        </div>
      ) : (
        <div className="space-y-2">
          {filtered.map((item) => (
            <div
              key={item.id}
              className={`card overflow-hidden ${currentAnalysis?.id === item.id ? 'border-[#00F5D4]/30 ring-1 ring-[#00F5D4]/20' : ''}`}
            >
              <button
                className="w-full flex items-center gap-3 px-4 py-3 hover:bg-[#161A24] transition-colors text-left"
                onClick={() => toggleExpand(item.id)}
              >
                <div className="flex-shrink-0">
                  {expanded === item.id ? <ChevronDown size={13} className="text-[#4A5568]" /> : <ChevronRight size={13} className="text-[#4A5568]" />}
                </div>

                <div className="flex-1 min-w-0">
                  <div className="text-xs font-mono text-[#E8ECF4] truncate">{item.errorMessage}</div>
                  <div className="flex items-center gap-2 mt-0.5">
                    <span className="text-[10px] text-[#4A5568] font-mono">
                      {formatDistanceToNow(new Date(item.timestamp), { addSuffix: true })}
                    </span>
                    <span className="text-[10px] text-[#4A5568]">|</span>
                    <span className="text-[10px] text-[#8892A4]">{item.language}</span>
                    {currentAnalysis?.id === item.id && (
                      <>
                        <span className="text-[10px] text-[#4A5568]">|</span>
                        <span className="text-[10px] font-mono text-[#00F5D4]">active</span>
                      </>
                    )}
                  </div>
                </div>

                <SeverityBadge severity={item.severity} />
              </button>

              {expanded === item.id && (
                <div className="border-t border-[#1E2433] animate-slide-up">
                  <div className="px-4 py-3 space-y-3">
                    <div>
                      <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-1.5">EXPLANATION</div>
                      <p className="text-xs text-[#8892A4] leading-relaxed">{item.explanation}</p>
                    </div>

                    <div>
                      <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-1.5">CAUSES</div>
                      <div className="text-xs text-[#8892A4] leading-relaxed">{item.causes?.join(' | ') || 'No causes recorded.'}</div>
                    </div>

                    <div>
                      <div className="flex items-center justify-between mb-1.5">
                        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">SUGGESTED FIX</div>
                        <button
                          onClick={() => copyText(item.fix)}
                          className="flex items-center gap-1 text-[10px] font-mono text-[#4A5568] hover:text-[#00F5D4] transition-colors"
                        >
                          <Copy size={10} /> Copy
                        </button>
                      </div>
                      <pre className="text-xs font-mono text-[#06D6A0] bg-[#0A0C10] rounded p-3 overflow-x-auto leading-relaxed whitespace-pre-wrap border border-[#1E2433]">
                        {item.fix}
                      </pre>
                    </div>

                    {item.resources?.length > 0 && (
                      <div>
                        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-1.5">SAFE LINKS & DOWNLOAD SOURCES</div>
                        <div className="space-y-2">
                          {item.resources.map((resource, index) => (
                            <a
                              key={`${resource.url}-${index}`}
                              href={resource.url}
                              target="_blank"
                              rel="noreferrer"
                              className="flex items-start justify-between gap-3 rounded border border-[#1E2433] bg-[#0A0C10] px-3 py-2.5 hover:border-[#00F5D4]/30 transition-colors"
                            >
                              <div className="min-w-0">
                                <div className="text-xs text-[#E8ECF4] break-words">{resource.label}</div>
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
                                <ExternalLink size={10} className="text-[#8892A4]" />
                              </div>
                            </a>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="flex items-center justify-between gap-3 flex-wrap">
                      <div className="space-y-2">
                        <div className="text-[10px] font-mono text-[#4A5568]">
                          Analyzed at {new Date(item.timestamp).toLocaleString()}
                        </div>
                        <button
                          onClick={() => resumeAnalysis(item)}
                          className="inline-flex items-center gap-1 text-[10px] font-mono px-2.5 py-1.5 rounded border border-[#06D6A0]/30 text-[#06D6A0] bg-[#06D6A0]/10 hover:bg-[#06D6A0]/20 transition-colors"
                        >
                          <Wrench size={10} /> Use in Guided Fix
                        </button>
                      </div>
                      <button
                        onClick={() => handleDelete(item.id)}
                        disabled={workingId === item.id}
                        className="inline-flex items-center gap-1 text-[10px] font-mono text-[#FF4D4D] hover:text-[#FF7B7B] disabled:opacity-40"
                      >
                        <Trash2 size={10} /> Delete
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
