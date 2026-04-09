import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Cpu,
  HardDrive,
  RefreshCw,
  Search,
  Sparkles,
  Wrench,
} from 'lucide-react'
import SeverityBadge from '../components/SeverityBadge'
import { getDashboard } from '../utils/api'
import { useApp } from '../utils/AppContext'

function MetricBar({ label, value, icon: Icon, color }) {
  return (
    <div className="card p-4 flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs text-[#8892A4] font-mono">
          <Icon size={12} style={{ color }} />
          {label}
        </div>
        <span className="text-sm font-bold font-mono" style={{ color }}>{value}%</span>
      </div>
      <div className="h-1.5 bg-[#1E2433] rounded-full overflow-hidden">
        <div
          className="h-full rounded-full transition-all duration-700"
          style={{ width: `${value}%`, background: color, boxShadow: `0 0 8px ${color}60` }}
        />
      </div>
    </div>
  )
}

function StatCard({ label, value, sub, icon: Icon, color }) {
  return (
    <div className="card p-4">
      <div className="flex items-start justify-between">
        <div>
          <div className="text-2xl font-bold font-mono" style={{ color }}>{value}</div>
          <div className="text-xs text-[#8892A4] mt-1">{label}</div>
          {sub && <div className="text-[10px] text-[#4A5568] font-mono mt-0.5">{sub}</div>}
        </div>
        <div className="w-8 h-8 rounded-lg flex items-center justify-center" style={{ background: `${color}15`, border: `1px solid ${color}30` }}>
          <Icon size={15} style={{ color }} />
        </div>
      </div>
    </div>
  )
}

export default function Dashboard() {
  const navigate = useNavigate()
  const { history, backendStatus, assistantStatus, currentAnalysis, setCurrentAnalysis } = useApp()
  const [dashboard, setDashboard] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        const data = await getDashboard()
        if (!cancelled) {
          setDashboard(data)
          setError('')
        }
      } catch (err) {
        if (!cancelled) {
          setError(err.message || 'Unable to load dashboard data')
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    load()
    const intervalId = window.setInterval(load, 15000)
    return () => {
      cancelled = true
      window.clearInterval(intervalId)
    }
  }, [])

  const summary = dashboard?.summary || {
    total_analyzed: history.length,
    critical_count: history.filter((entry) => entry.severity === 'critical').length,
    fixes_applied: backendStatus.fixesApplied || 0,
    avg_fix_time_seconds: 0,
    uptime: '--',
  }
  const metrics = dashboard?.metrics || { cpu: 0, memory: 0, activity: 0 }
  const recent = dashboard?.recentErrors?.length ? dashboard.recentErrors : history.slice(0, 4)

  function resumeFromDashboard(entry) {
    setCurrentAnalysis(entry)
    navigate('/autofix')
  }

  function handleQuickAction(to) {
    if (to !== '/autofix') {
      navigate(to)
      return
    }

    if (currentAnalysis) {
      navigate('/autofix')
      return
    }

    const fallbackAnalysis = recent[0] || history[0]
    if (fallbackAnalysis) {
      setCurrentAnalysis(fallbackAnalysis)
      navigate('/autofix')
      return
    }

    navigate('/analyzer')
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <div className="text-xs font-mono text-[#00F5D4] mb-1">// CTRL + YOU OVERVIEW</div>
          <h2 className="text-xl font-display font-bold text-[#E8ECF4]">
            AI desktop troubleshooter, ready when you are
          </h2>
          <p className="text-sm text-[#8892A4]">
            {summary.total_analyzed} analyses stored | {summary.critical_count} urgent issues | {assistantStatus.available ? 'Gemini connected' : 'local fallback ready'}
          </p>
        </div>
        <div className="text-right">
          <div className="text-xs font-mono text-[#4A5568]">BACKEND UPTIME</div>
          <div className="text-sm font-mono text-[#06D6A0]">{summary.uptime}</div>
        </div>
      </div>

      {error && (
        <div className="card px-4 py-3 text-xs font-mono text-[#FF4D4D] border-[#FF4D4D]/20">
          {error}
        </div>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard label="Issues Analyzed" value={summary.total_analyzed} sub="saved diagnoses" icon={Search} color="#00F5D4" />
        <StatCard label="Critical Issues" value={summary.critical_count} sub="needs attention" icon={AlertCircle} color="#FF4D4D" />
        <StatCard label="Fix Runs" value={summary.fixes_applied} sub="guided / recorded" icon={CheckCircle2} color="#06D6A0" />
        <StatCard label="Avg. Plan Time" value={`${summary.avg_fix_time_seconds || 0}s`} sub="estimated sequence" icon={Clock} color="#3B82F6" />
      </div>

      <div>
        <div className="flex items-center justify-between mb-3">
          <div className="text-[10px] font-mono text-[#4A5568] tracking-widest">LIVE METRICS</div>
          {loading && <RefreshCw size={12} className="text-[#4A5568] animate-spin" />}
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <MetricBar label="CPU USAGE" value={metrics.cpu} icon={Cpu} color="#00F5D4" />
          <MetricBar label="MEMORY" value={metrics.memory} icon={HardDrive} color="#FFD166" />
          <MetricBar label="ACTIVITY" value={metrics.activity} icon={Activity} color="#3B82F6" />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2">
          <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">RECENT ISSUES</div>
          <div className="card overflow-hidden">
            {recent.length === 0 ? (
              <div className="p-8 text-center text-sm text-[#4A5568] font-mono">No analyses stored yet.</div>
            ) : (
              recent.map((entry, index) => (
                <div
                  key={entry.id}
                  className={`flex items-start gap-3 px-4 py-3 hover:bg-[#161A24] transition-colors cursor-pointer ${index < recent.length - 1 ? 'border-b border-[#1E2433]' : ''}`}
                  onClick={() => resumeFromDashboard(entry)}
                >
                  <Activity size={13} className="text-[#4A5568] mt-0.5 flex-shrink-0" />
                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-mono text-[#E8ECF4] truncate">{entry.errorMessage}</div>
                    <div className="flex items-center gap-2 mt-1">
                      <span className="text-[10px] text-[#4A5568] font-mono">
                        {new Date(entry.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                      </span>
                      <span className="text-[10px] text-[#4A5568]">|</span>
                      <span className="text-[10px] text-[#8892A4]">{entry.language}</span>
                    </div>
                  </div>
                  <SeverityBadge severity={entry.severity} />
                </div>
              ))
            )}
          </div>
        </div>

        <div>
          <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">QUICK ACTIONS</div>
          <div className="space-y-2">
            {[
              { label: 'Analyze New Issue', desc: 'Parse a Windows or install problem', to: '/analyzer', color: '#00F5D4', icon: Search },
              { label: 'Review Guided Plan', desc: 'Resume the safest next sequence', to: '/autofix', color: '#06D6A0', icon: Wrench },
              { label: 'Inspect System State', desc: 'Open live machine details', to: '/system', color: '#3B82F6', icon: Sparkles },
            ].map(({ label, desc, to, color, icon: Icon }) => (
              <button
                key={to}
                onClick={() => handleQuickAction(to)}
                className="w-full card px-4 py-3 flex items-center gap-3 hover:border-[#2A3244] transition-all group text-left"
              >
                <div className="w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0" style={{ background: `${color}15`, border: `1px solid ${color}30` }}>
                  <Icon size={13} style={{ color }} />
                </div>
                <div className="flex-1">
                  <div className="text-xs font-medium text-[#E8ECF4]">{label}</div>
                  <div className="text-[10px] text-[#4A5568]">{desc}</div>
                </div>
                <ArrowRight size={13} className="text-[#4A5568] group-hover:text-[#8892A4] transition-colors" />
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
