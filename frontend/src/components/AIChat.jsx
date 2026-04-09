import React, { useEffect, useRef, useState } from 'react'
import {
  X,
  Send,
  Bot,
  User,
  Loader2,
  Shield,
  Play,
  ThumbsUp,
  ThumbsDown,
  Sparkles,
} from 'lucide-react'
import {
  chatWithAssistant,
  runAssistantAction,
  submitAssistantFeedback,
} from '../utils/api'
import { useApp } from '../utils/AppContext'

function shouldAutoRunResponse(data) {
  return Boolean(data?.auto_run) && Array.isArray(data?.actions) && data.actions.length === 1
}

function ActionCard({ action, issueSignature, onRun, running, onFeedback, showRun = true, showFeedback = false }) {
  return (
    <div className="rounded-lg border border-[#1E2433] bg-[#10141D] p-3 space-y-2">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-xs font-semibold text-[#E8ECF4]">{action.label}</div>
          <div className="text-[11px] text-[#8892A4] mt-1 leading-relaxed">{action.summary}</div>
        </div>
        <div className="text-[10px] font-mono px-2 py-1 rounded border border-[#1E2433] text-[#8892A4] bg-[#0B0E14] whitespace-nowrap">
          {Math.round((action.score || 0.5) * 100)}%
        </div>
      </div>

      <div className="flex items-center gap-2 flex-wrap text-[10px] font-mono">
        <span className={`px-2 py-1 rounded border ${action.risk === 'medium'
          ? 'border-[#FFD166]/30 text-[#FFD166] bg-[#FFD166]/10'
          : action.risk === 'low'
            ? 'border-[#3B82F6]/30 text-[#3B82F6] bg-[#3B82F6]/10'
            : 'border-[#06D6A0]/30 text-[#06D6A0] bg-[#06D6A0]/10'
          }`}
        >
          {action.risk} risk
        </span>
        <span className="px-2 py-1 rounded border border-[#A855F7]/30 text-[#A855F7] bg-[#A855F7]/10">
          {action.kind}
        </span>
        {action.requires_admin && (
          <span className="px-2 py-1 rounded border border-[#FF4D4D]/30 text-[#FF4D4D] bg-[#FF4D4D]/10">
            admin
          </span>
        )}
      </div>

      {showRun && (
        <div className="flex items-center gap-2 pt-1">
          <button
            onClick={() => onRun(issueSignature, action)}
            disabled={running}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/30 text-[#00F5D4] text-xs font-mono hover:bg-[#00F5D4]/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {running ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
            {action.requires_admin ? 'Allow & Request Admin' : 'Allow & Run'}
          </button>
          <div className="text-[10px] text-[#4A5568] font-mono">Runs only after your click</div>
        </div>
      )}

      {showFeedback && onFeedback && (
        <div className="flex items-center gap-2 pt-1">
          <div className="text-[10px] text-[#4A5568] font-mono mr-1">Did this work?</div>
          <button
            onClick={() => onFeedback(issueSignature, action, true)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-[#06D6A0]/30 text-[#06D6A0] bg-[#06D6A0]/10 text-[10px] font-mono hover:bg-[#06D6A0]/20 transition-colors"
          >
            <ThumbsUp size={11} /> Worked
          </button>
          <button
            onClick={() => onFeedback(issueSignature, action, false)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-[#FF4D4D]/30 text-[#FF4D4D] bg-[#FF4D4D]/10 text-[10px] font-mono hover:bg-[#FF4D4D]/20 transition-colors"
          >
            <ThumbsDown size={11} /> Failed
          </button>
        </div>
      )}
    </div>
  )
}

export default function AIChat({ onClose }) {
  const { currentAnalysis, assistantStatus, checkAssistant, showNotification } = useApp()
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      text: 'I am AI Based trouble shooter. How can I help you today? Tell me the error, setup task, or Windows issue. Low-risk desktop controls can run locally right away, while higher-risk changes still wait for your approval.',
      provider: 'local',
      actions: [],
      manualSteps: [],
      issueSignature: 'assistant_overview',
    },
  ])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [runningAction, setRunningAction] = useState('')
  const bottomRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  useEffect(() => {
    checkAssistant()
  }, [checkAssistant])

  async function executeAssistantAction(issueSignature, action, { autoTriggered = false } = {}) {
    const key = `${issueSignature}:${action.id}`
    setRunningAction(key)
    try {
      const result = await runAssistantAction(issueSignature, action.id, {
        approved: true,
        asAdmin: action.requires_admin,
        params: action.params || {},
      })
      setMessages((prev) => [...prev, {
        role: 'assistant',
        text: result.output,
        provider: 'local-action',
        actions: result.executed && result.action ? [result.action] : [],
        manualSteps: [],
        issueSignature,
        feedbackEnabled: result.executed,
      }])
      if (autoTriggered) {
        showNotification(result.admin_requested ? 'Windows requested elevation for that command.' : 'Low-risk local command ran automatically.')
      } else {
        showNotification(result.admin_requested ? 'Windows requested elevation for that action.' : 'Action sent to your PC.')
      }
    } catch (error) {
      setMessages((prev) => [...prev, {
        role: 'assistant',
        text: error.message || 'That action could not be executed.',
        provider: 'local-action',
        actions: [],
        manualSteps: [],
        issueSignature,
      }])
      showNotification(error.message || 'Action failed to execute.', 'error')
    } finally {
      setRunningAction('')
    }
  }

  async function handleSend() {
    const question = input.trim()
    if (!question || loading) return

    const context = currentAnalysis
      ? `${currentAnalysis.language} | ${currentAnalysis.severity} | ${currentAnalysis.errorMessage}`
      : ''

    setInput('')
    setMessages((prev) => [...prev, { role: 'user', text: question }])
    setLoading(true)

    try {
      const data = await chatWithAssistant(question, context)
      const autoRun = shouldAutoRunResponse(data)
      const autoAction = autoRun ? data.actions[0] : null
      setMessages((prev) => [...prev, {
        role: 'assistant',
        text: autoRun
          ? `${data.response} Running it now locally because this is a low-risk desktop command.`
          : data.response,
        provider: data.provider,
        actions: autoRun ? [] : (data.actions || []),
        manualSteps: data.manual_steps || [],
        issueSignature: data.issue_signature,
        systemSummary: data.system_summary || null,
      }])
      if (autoAction) {
        await executeAssistantAction(data.issue_signature, autoAction, { autoTriggered: true })
      }
    } catch (error) {
      setMessages((prev) => [...prev, {
        role: 'assistant',
        text: error.message || 'I could not reach the assistant backend just now, so no actions were generated.',
        provider: 'local',
        actions: [],
        manualSteps: [],
        issueSignature: 'general_support',
      }])
    } finally {
      setLoading(false)
    }
  }

  async function handleRun(issueSignature, action) {
    await executeAssistantAction(issueSignature, action)
  }

  async function handleFeedback(issueSignature, action, worked) {
    try {
      await submitAssistantFeedback(issueSignature, action.id, worked, action.params || {})
      showNotification(worked ? 'Marked as worked. Future ranking updated.' : 'Marked as failed. Future ranking updated.')
    } catch (error) {
      showNotification(error.message || 'Could not store feedback.', 'error')
    }
  }

  return (
    <aside className="flex flex-col w-[380px] min-w-[380px] h-full bg-[#0F1117] border-l border-[#1E2433] animate-slide-up">
      <div className="flex items-center justify-between px-4 py-3 border-b border-[#1E2433]">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-7 h-7 rounded bg-[#00F5D4]/10 border border-[#00F5D4]/30 flex items-center justify-center">
            <Sparkles size={13} className="text-[#00F5D4]" />
          </div>
          <div className="min-w-0">
            <div className="text-sm font-display font-semibold text-[#E8ECF4]">Ctrl + You Assistant</div>
            <div className="text-[10px] font-mono text-[#4A5568] truncate">
              {assistantStatus.available ? `${assistantStatus.model} ready` : assistantStatus.message}
            </div>
          </div>
        </div>
        <button onClick={onClose} className="text-[#4A5568] hover:text-[#E8ECF4] transition-colors">
          <X size={15} />
        </button>
      </div>

      <div className="px-4 py-2 border-b border-[#1E2433] bg-[#0C1017] text-[10px] font-mono text-[#8892A4] flex items-center gap-2">
        <Shield size={11} className="text-[#FFD166]" />
        Low-risk desktop controls can auto-run. Higher-risk changes still wait for your click.
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.map((message, index) => (
          <div key={index} className={`flex gap-2 ${message.role === 'user' ? 'justify-end' : ''}`}>
            {message.role !== 'user' && (
              <div className="w-6 h-6 rounded bg-[#00F5D4]/10 border border-[#00F5D4]/20 flex-shrink-0 flex items-center justify-center mt-0.5">
                <Bot size={12} className="text-[#00F5D4]" />
              </div>
            )}

            <div className={`max-w-[90%] rounded-lg px-3 py-2 text-xs leading-relaxed font-body ${message.role === 'assistant'
              ? 'bg-[#161A24] border border-[#1E2433] text-[#E8ECF4]'
              : 'bg-[#3B82F6]/10 border border-[#3B82F6]/20 text-[#E8ECF4] text-right'
            }`}
            >
              <div>{message.text}</div>

              {message.provider && message.role === 'assistant' && (
                <div className="mt-2 text-[10px] font-mono text-[#4A5568] uppercase tracking-widest">
                  {message.provider}
                </div>
              )}

              {message.manualSteps?.length > 0 && (
                <div className="mt-3 space-y-1.5">
                  {message.manualSteps.map((step, stepIndex) => (
                    <div key={stepIndex} className="text-[11px] text-[#8892A4] flex gap-2">
                      <span className="text-[#00F5D4]">-</span>
                      <span>{step}</span>
                    </div>
                  ))}
                </div>
              )}

              {message.actions?.length > 0 && (
                <div className="mt-3 space-y-2">
                  {message.actions.map((action) => (
                    <ActionCard
                      key={`${message.issueSignature}:${action.id}`}
                      action={action}
                      issueSignature={message.issueSignature}
                      onRun={handleRun}
                      showRun={!message.feedbackEnabled}
                      showFeedback={Boolean(message.feedbackEnabled)}
                      running={runningAction === `${message.issueSignature}:${action.id}`}
                      onFeedback={message.feedbackEnabled ? handleFeedback : null}
                    />
                  ))}
                </div>
              )}

              {message.systemSummary && (
                <div className="mt-3 rounded-lg border border-[#1E2433] bg-[#0C1017] px-3 py-2 text-[10px] font-mono text-[#4A5568]">
                  {message.systemSummary.os} - CPU {message.systemSummary.cpu_percent}% - RAM {message.systemSummary.memory_percent}%
                </div>
              )}
            </div>

            {message.role === 'user' && (
              <div className="w-6 h-6 rounded bg-[#3B82F6]/10 border border-[#3B82F6]/20 flex-shrink-0 flex items-center justify-center mt-0.5">
                <User size={12} className="text-[#3B82F6]" />
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div className="flex gap-2">
            <div className="w-6 h-6 rounded bg-[#00F5D4]/10 border border-[#00F5D4]/20 flex-shrink-0 flex items-center justify-center mt-0.5">
              <Bot size={12} className="text-[#00F5D4]" />
            </div>
            <div className="bg-[#161A24] border border-[#1E2433] rounded-lg px-3 py-2">
              <Loader2 size={14} className="text-[#00F5D4] animate-spin" />
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="p-3 border-t border-[#1E2433] space-y-2">
        <div className="text-[10px] text-[#4A5568] font-mono">Examples: dll missing, no internet, java path issue, slow startup, camera not working, play Chanel on Apple Music</div>
        <div className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => event.key === 'Enter' && handleSend()}
            placeholder="Describe the issue or task on this PC..."
            className="flex-1 bg-[#13161E] border border-[#1E2433] rounded-lg px-3 py-2 text-xs font-mono text-[#E8ECF4] placeholder-[#4A5568] outline-none focus:border-[#00F5D4]/40 transition-colors"
          />
          <button
            onClick={handleSend}
            disabled={!input.trim() || loading}
            className="w-9 h-9 rounded-lg bg-[#00F5D4]/10 border border-[#00F5D4]/30 flex items-center justify-center text-[#00F5D4] hover:bg-[#00F5D4]/20 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            {loading ? <Loader2 size={13} className="animate-spin" /> : <Send size={13} />}
          </button>
        </div>
      </div>
    </aside>
  )
}
