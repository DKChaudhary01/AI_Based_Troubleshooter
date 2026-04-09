import React, { useEffect, useState } from 'react'
import { Wrench, CheckCircle2, Play, AlertTriangle, Loader2 } from 'lucide-react'
import SeverityBadge from '../components/SeverityBadge'
import { useApp } from '../utils/AppContext'
import { applyFix, getFixPlan } from '../utils/api'
import { useNavigate } from 'react-router-dom'

function buildLocalSteps(analysis) {
  if (!analysis) return []
  const base = [
    { id: 1, label: 'Capture current state', desc: 'Keep the exact error or installer state visible before changing anything.', risk: 'none', duration: '~0.3s' },
    { id: 2, label: 'Confirm the likely root cause', desc: 'Review the guidance and match it against what is happening on the PC.', risk: 'none', duration: '~0.5s' },
    { id: 3, label: 'Run the safest approved action', desc: 'Use the assistant panel if you want the app to execute a permission-gated local action.', risk: 'low', duration: '~0.8s' },
    { id: 4, label: 'Verify the fix', desc: 'Repeat the failing install or task and confirm whether the original issue is gone.', risk: 'none', duration: '~1.0s' },
  ]

  if (analysis.severity === 'critical') {
    base.push({ id: 5, label: 'Escalate to repair actions', desc: 'If the first pass fails, use an elevated repair action such as SFC or DISM from the assistant.', risk: 'medium', duration: '~0.7s' })
  }

  return base
}

const RISK_COLOR = { none: '#06D6A0', low: '#3B82F6', medium: '#FFD166', high: '#FF4D4D' }

export default function AutoFix() {
  const navigate = useNavigate()
  const { currentAnalysis, showNotification, checkBackend } = useApp()
  const [steps, setSteps] = useState([])
  const [loadingPlan, setLoadingPlan] = useState(false)
  const [applying, setApplying] = useState(false)
  const [applied, setApplied] = useState(false)
  const [stepIdx, setStepIdx] = useState(-1)
  const [done, setDone] = useState([])

  useEffect(() => {
    let cancelled = false

    async function loadPlan() {
      if (!currentAnalysis) return
      setLoadingPlan(true)
      setApplied(false)
      setDone([])
      setStepIdx(-1)

      try {
        const plan = await getFixPlan(currentAnalysis)
        if (!cancelled) {
          setSteps(plan.steps || [])
        }
      } catch {
        if (!cancelled) {
          setSteps(buildLocalSteps(currentAnalysis))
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

  async function handleApplyFix() {
    setApplying(true)
    setDone([])

    for (let index = 0; index < steps.length; index += 1) {
      setStepIdx(index)
      await new Promise((resolve) => window.setTimeout(resolve, 450 + index * 120))
      setDone((prev) => [...prev, steps[index].id])
    }

    try {
      const result = await applyFix(currentAnalysis)
      showNotification(`Guided fix sequence recorded (${result.duration_seconds}s).`)
      await checkBackend()
    } catch {
      showNotification('Guided fix walkthrough completed locally. Backend run was not recorded.', 'error')
    } finally {
      setStepIdx(-1)
      setApplying(false)
      setApplied(true)
    }
  }

  if (!currentAnalysis) {
    return (
      <div className="flex flex-col items-center justify-center h-64 gap-4 animate-fade-in">
        <div className="w-14 h-14 rounded-2xl bg-[#FFD166]/10 border border-[#FFD166]/20 flex items-center justify-center">
          <AlertTriangle size={24} className="text-[#FFD166]" />
        </div>
        <div className="text-center">
          <div className="text-sm font-display font-semibold text-[#E8ECF4]">No analysis loaded</div>
          <div className="text-xs text-[#4A5568] font-mono mt-1">Analyze an issue first to generate a guided plan.</div>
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
    <div className="space-y-5 animate-fade-in max-w-3xl">
      <div className="text-[10px] font-mono text-[#00F5D4]">// GUIDED FIX PLAN</div>

      <div className="card p-4 flex items-start gap-3">
        <div className="w-8 h-8 rounded-lg bg-[#06D6A0]/10 border border-[#06D6A0]/20 flex items-center justify-center flex-shrink-0">
          <Wrench size={14} className="text-[#06D6A0]" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-[#E8ECF4] font-display">Plan Ready</span>
            <SeverityBadge severity={currentAnalysis.severity} />
          </div>
          <div className="text-xs font-mono text-[#8892A4] truncate">{currentAnalysis.errorMessage}</div>
          <div className="text-[10px] text-[#4A5568] mt-1">{steps.length} guided steps generated</div>
        </div>
      </div>

      <div>
        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">PLAN STEPS</div>
        <div className="card overflow-hidden">
          {loadingPlan ? (
            <div className="px-4 py-6 text-sm font-mono text-[#4A5568] flex items-center gap-2">
              <Loader2 size={14} className="animate-spin" /> Loading plan...
            </div>
          ) : steps.length === 0 ? (
            <div className="px-4 py-6 text-sm font-mono text-[#4A5568]">No guided steps available.</div>
          ) : (
            steps.map((step, index) => {
              const isDone = done.includes(step.id)
              const isCurrent = applying && stepIdx === index
              const riskColor = RISK_COLOR[step.risk] || '#8892A4'

              return (
                <div
                  key={step.id}
                  className={`flex items-start gap-3 px-4 py-3 transition-colors border-b border-[#1E2433] last:border-0 ${isCurrent ? 'bg-[#00F5D4]/5' : isDone ? 'bg-[#06D6A0]/3' : ''}`}
                >
                  <div className={`w-5 h-5 rounded-full flex-shrink-0 flex items-center justify-center text-[10px] font-mono mt-0.5 ${isDone
                    ? 'bg-[#06D6A0]/20 border border-[#06D6A0]/40 text-[#06D6A0]'
                    : isCurrent
                      ? 'bg-[#00F5D4]/10 border border-[#00F5D4]/40'
                      : 'bg-[#1E2433] border border-[#2A3244] text-[#4A5568]'
                  }`}
                  >
                    {isDone ? <CheckCircle2 size={11} /> : isCurrent ? <Loader2 size={11} className="animate-spin text-[#00F5D4]" /> : step.id}
                  </div>

                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <span className={`text-xs font-medium ${isDone ? 'text-[#06D6A0]' : 'text-[#E8ECF4]'}`}>{step.label}</span>
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded border" style={{ color: riskColor, borderColor: `${riskColor}30`, background: `${riskColor}10` }}>
                        {step.risk} risk
                      </span>
                    </div>
                    <div className="text-[10px] text-[#4A5568] mt-0.5">{step.desc}</div>
                  </div>

                  <div className="text-[10px] font-mono text-[#4A5568]">{step.duration}</div>
                </div>
              )
            })
          )}
        </div>
      </div>

      {applied ? (
        <div className="card p-5 flex items-center gap-4 border-[#06D6A0]/30" style={{ boxShadow: '0 0 20px rgba(6,214,160,0.08)' }}>
          <div className="w-10 h-10 rounded-xl bg-[#06D6A0]/10 border border-[#06D6A0]/30 flex items-center justify-center">
            <CheckCircle2 size={20} className="text-[#06D6A0]" />
          </div>
          <div>
            <div className="text-sm font-display font-semibold text-[#06D6A0]">Guided run completed</div>
            <div className="text-xs text-[#4A5568] font-mono mt-0.5">{steps.length} steps processed</div>
          </div>
        </div>
      ) : (
        <div className="flex items-center gap-3 flex-wrap">
          <button
            onClick={handleApplyFix}
            disabled={applying || loadingPlan || steps.length === 0}
            className="flex items-center gap-2 px-5 py-2.5 rounded-lg bg-[#06D6A0]/10 border border-[#06D6A0]/30 text-[#06D6A0] text-sm font-mono font-medium hover:bg-[#06D6A0]/20 disabled:opacity-60 disabled:cursor-not-allowed transition-all"
          >
            {applying ? <><Loader2 size={14} className="animate-spin" /> Processing...</> : <><Play size={14} /> Record Guided Run</>}
          </button>
          <div className="text-[10px] text-[#4A5568] font-mono">
            {applying ? `Step ${stepIdx + 1} of ${steps.length}` : 'Use the assistant panel for actual permission-gated local execution.'}
          </div>
        </div>
      )}
    </div>
  )
}
