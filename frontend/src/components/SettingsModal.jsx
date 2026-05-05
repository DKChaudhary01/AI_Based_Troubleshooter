import React, { useEffect, useRef, useState } from 'react'
import { Check, ClipboardPaste, Globe2, Keyboard, KeyRound, Loader2, Mic, Play, RefreshCw, Save, Settings2, ShieldCheck, Sparkles, Volume2, X } from 'lucide-react'
import {
  getAutoStartStatus,
  getDownloadAutomationPolicy,
  getProviderKeys,
  restartDesktopApp,
  runAssistantAction,
  saveProviderKey,
  setAutoStartEnabled,
  setDownloadAutomationPolicy,
  synthesizeAssistantSpeech,
} from '../utils/api'
import { useApp } from '../utils/AppContext'
import { NAV_ITEMS } from './Sidebar'
import {
  buildVoicePreviewText,
  findPreferredSpeechVoice,
  getVoiceEngineOption,
  getVoiceProfile,
  normalizeVoiceEngine,
  VOICE_ENGINE_OPTIONS,
  VOICE_PROFILE_OPTIONS,
  normalizeVoiceProfile,
} from '../utils/voiceProfiles'

const DEFAULT_MODE_OPTIONS = [
  ...NAV_ITEMS.map((item) => ({ value: item.to, label: item.label })),
]

const SHORTCUT_OPTIONS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0', '`', 'u', 'i', 'o', 'p', 'shift+s', 'shift+r', 'alt+r']
const SHORTCUT_ITEMS = [
  ...DEFAULT_MODE_OPTIONS.map((option) => ({ key: option.value, label: option.label })),
  { key: 'capture', label: 'Screenshot Capture' },
  { key: 'sidebarToggle', label: 'Collapse / expand sidebar' },
  { key: 'settings', label: 'Open Settings' },
  { key: 'voiceRepliesToggle', label: 'Toggle Voice Replies' },
  { key: 'readLastResponse', label: 'Read Last Response' },
]

function formatShortcutOption(option) {
  const value = String(option || '').trim()
  const parts = value.split('+').map((part) => part.trim()).filter(Boolean)
  const key = parts.pop() || value
  const modifiers = parts.map((part) => part.charAt(0).toUpperCase() + part.slice(1).toLowerCase())
  return `Ctrl+${modifiers.length ? `${modifiers.join('+')}+` : ''}${key.toUpperCase()}`
}

function isPermissionDenied(error) {
  const text = String(error?.message || error || '').toLowerCase()
  return text.includes('permission denied') || text.includes('notallowederror') || text.includes('denied')
}

function SettingRow({ label, desc, children }) {
  return (
    <div className="flex min-w-0 flex-col gap-3 rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <div className="text-sm font-medium text-[#E8ECF4]">{label}</div>
        <div className="mt-1 text-[11px] leading-relaxed text-[#6D7A90]">{desc}</div>
      </div>
      <div className="min-w-0 shrink-0 sm:max-w-[52%]">{children}</div>
    </div>
  )
}

function ProviderStatusCard({ title, status, selected, children }) {
  const available = title === 'Local' ? true : Boolean(status?.available)
  return (
    <div className={`rounded-2xl border px-3 py-3 ${
      selected
        ? 'border-[#4F8CFF]/35 bg-[#122033]'
        : available
          ? 'border-[#1E2433] bg-[#10141D]'
          : 'border-[#321919] bg-[#160D10]'
    }`}
    >
      <div className="flex items-center justify-between gap-3">
        <div className="text-sm font-medium text-[#E8ECF4]">{title}</div>
        <span className={`inline-block h-2.5 w-2.5 rounded-full ${available ? 'bg-[#06D6A0]' : 'bg-[#FF6B6B]'}`} />
      </div>
      <div className="mt-2 text-[10px] font-mono text-[#4A5568]">
        {selected ? 'selected' : available ? 'available' : 'offline'}
      </div>
      <div className="mt-2 text-[11px] leading-relaxed text-[#8892A4]">
        {status?.message || (title === 'Local' ? 'Safe commands and fix rules are always available.' : 'No provider message yet.')}
      </div>
      {children ? (
        <div className="mt-3 border-t border-[#1E2433] pt-3">
          {children}
        </div>
      ) : null}
    </div>
  )
}

function ProviderKeyCard({
  provider,
  title,
  keyInfo,
  draft,
  busy,
  onDraftChange,
  onPaste,
  onSave,
  onClear,
}) {
  const configured = Boolean(keyInfo?.configured)
  return (
    <div className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-sm font-medium text-[#E8ECF4]">
            <KeyRound size={13} className="text-[#B7FFF5]" />
            API key
          </div>
          <div className="mt-1 text-[10px] font-mono text-[#4A5568]">
            {configured ? `configured via ${keyInfo?.source || 'local config'} (${keyInfo?.masked || 'masked'})` : 'not configured'}
          </div>
        </div>
        <span className={`rounded-full border px-2 py-1 text-[9px] font-mono ${
          configured
            ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
            : 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FFB3B3]'
        }`}
        >
          {configured ? 'saved' : 'missing'}
        </span>
      </div>

      <div className="mt-3 flex gap-2">
        <input
          type="password"
          value={draft}
          onChange={(event) => onDraftChange(provider, event.target.value)}
          className="min-w-0 flex-1 rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none placeholder:text-[#4A5568]"
          placeholder={`Paste ${title} key here`}
          autoComplete="off"
          spellCheck={false}
        />
        <button
          onClick={() => onPaste(provider)}
          className="inline-flex items-center gap-1 rounded-xl border border-[#1E2433] bg-[#121722] px-2.5 py-2 text-[11px] font-mono text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
          title={`Paste ${title} key from clipboard`}
        >
          <ClipboardPaste size={12} />
          Paste
        </button>
      </div>

      <div className="mt-3 flex flex-wrap justify-end gap-2">
        {configured ? (
          <button
            onClick={() => onClear(provider)}
            disabled={busy}
            className="inline-flex items-center gap-2 rounded-xl border border-[#321919] bg-[#160D10] px-3 py-2 text-[11px] font-mono text-[#FFB3B3] transition-colors hover:bg-[#241016] disabled:opacity-50"
          >
            Clear
          </button>
        ) : null}
        <button
          onClick={() => onSave(provider)}
          disabled={busy || !draft.trim()}
          className="inline-flex items-center gap-2 rounded-xl border border-[#4F8CFF]/30 bg-[#4F8CFF]/10 px-3 py-2 text-[11px] font-mono text-[#B6D3FF] transition-colors hover:bg-[#4F8CFF]/20 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? <Loader2 size={12} className="animate-spin" /> : <Save size={12} />}
          Update API
        </button>
      </div>
    </div>
  )
}

export default function SettingsModal({ open, onClose, appSettings, updateAppSettings, updateShortcutBinding }) {
  const { assistantPreference, assistantStatus, checkAssistant, refreshEverything, setAssistantPreference, showNotification, backendStatus } = useApp()
  const [autostartEnabled, setAutostartEnabledState] = useState(false)
  const [autostartBusy, setAutostartBusy] = useState(false)
  const [autostartTarget, setAutostartTarget] = useState('')
  const [microphonePermission, setMicrophonePermission] = useState('unknown')
  const [microphoneBusy, setMicrophoneBusy] = useState(false)
  const [downloadPolicy, setDownloadPolicyState] = useState({
    allow_remote_downloads: false,
    trusted_domains: [],
    max_version_attempts: 5,
    scan_with_defender: true,
    check_virustotal: false,
    virustotal_api_key: '',
  })
  const [downloadPolicyBusy, setDownloadPolicyBusy] = useState(false)
  const [previewBusy, setPreviewBusy] = useState('')
  const [relaunchBusy, setRelaunchBusy] = useState(false)
  const [providerKeys, setProviderKeys] = useState({ providers: {} })
  const [providerKeyDrafts, setProviderKeyDrafts] = useState({ openai: '', gemini: '' })
  const [providerKeyBusy, setProviderKeyBusy] = useState('')
  const previewAudioRef = useRef(null)

  function stopVoicePreview() {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    if (previewAudioRef.current) {
      previewAudioRef.current.pause()
      previewAudioRef.current = null
    }
    setPreviewBusy('')
  }

  async function refreshMicrophonePermission() {
    if (typeof window === 'undefined') {
      setMicrophonePermission('unavailable')
      return
    }

    const permissionsApi = window.navigator?.permissions
    if (!permissionsApi?.query) {
      setMicrophonePermission('unknown')
      return
    }

    try {
      const status = await permissionsApi.query({ name: 'microphone' })
      setMicrophonePermission(status?.state || 'unknown')
    } catch {
      setMicrophonePermission('unknown')
    }
  }

  useEffect(() => {
    if (!open) return undefined

    let cancelled = false
    async function loadAutostart() {
      try {
        const data = await getAutoStartStatus()
        if (!cancelled) {
          setAutostartEnabledState(Boolean(data.enabled))
          setAutostartTarget(data.target || '')
        }
      } catch {
        if (!cancelled) {
          setAutostartEnabledState(false)
          setAutostartTarget('')
        }
      }

      try {
        const policy = await getDownloadAutomationPolicy()
        if (!cancelled) {
          setDownloadPolicyState({
            allow_remote_downloads: Boolean(policy.allow_remote_downloads),
            trusted_domains: Array.isArray(policy.trusted_domains) ? policy.trusted_domains : [],
            max_version_attempts: Number(policy.max_version_attempts) || 5,
            scan_with_defender: Boolean(policy.scan_with_defender),
            check_virustotal: Boolean(policy.check_virustotal),
            virustotal_api_key: String(policy.virustotal_api_key || ''),
          })
        }
      } catch {
        if (!cancelled) {
          setDownloadPolicyState((prev) => ({ ...prev }))
        }
      }

      try {
        const keys = await getProviderKeys()
        if (!cancelled) {
          setProviderKeys(keys || { providers: {} })
        }
      } catch {
        if (!cancelled) {
          setProviderKeys({ providers: {} })
        }
      }

      if (!cancelled) {
        await refreshMicrophonePermission()
      }
    }

    loadAutostart()
    return () => {
      cancelled = true
    }
  }, [open])

  useEffect(() => () => {
    stopVoicePreview()
  }, [])

  if (!open) return null

  async function handleAutoStartToggle() {
    if (autostartBusy) return
    setAutostartBusy(true)
    try {
      const data = await setAutoStartEnabled(!autostartEnabled)
      setAutostartEnabledState(Boolean(data.enabled))
      setAutostartTarget(data.target || '')
      showNotification(data.enabled ? 'CTRL+YOU will start with Windows.' : 'CTRL+YOU startup launch was turned off.')
    } catch (error) {
      showNotification(error.message || 'Could not update startup preference.', 'error')
    } finally {
      setAutostartBusy(false)
    }
  }

  async function handleRelaunchApp() {
    if (relaunchBusy) return
    setRelaunchBusy(true)
    try {
      showNotification('Relaunching CTRL+YOU...')
      await restartDesktopApp()
    } catch (error) {
      setRelaunchBusy(false)
      showNotification(error.message || 'Could not relaunch CTRL+YOU from here.', 'error')
    }
  }

  function updateProviderKeyDraft(provider, value) {
    setProviderKeyDrafts((prev) => ({ ...prev, [provider]: value }))
  }

  async function handlePasteProviderKey(provider) {
    try {
      const text = await window.navigator?.clipboard?.readText?.()
      if (!text) {
        showNotification('Clipboard is empty or unavailable.', 'error')
        return
      }
      updateProviderKeyDraft(provider, text.trim())
      showNotification(`${provider === 'openai' ? 'OpenAI' : 'Gemini'} key pasted. Press Update API to validate and apply it.`)
    } catch (error) {
      showNotification(error.message || 'Could not read clipboard. Paste manually into the key field.', 'error')
    }
  }

  async function handleSaveProviderKey(provider, clear = false) {
    if (providerKeyBusy) return
    const label = provider === 'openai' ? 'OpenAI' : 'Gemini'
    setProviderKeyBusy(provider)
    try {
      const saved = await saveProviderKey({
        provider,
        apiKey: providerKeyDrafts[provider] || '',
        clear,
      })
      setProviderKeyDrafts((prev) => ({ ...prev, [provider]: '' }))
      const keys = await getProviderKeys().catch(() => null)
      if (keys) {
        setProviderKeys(keys)
      }
      await checkAssistant(assistantPreference)
      showNotification(saved.message || `${label} API ${clear ? 'cleared' : 'integrated successfully'}.`)
      if (saved.restart_recommended) {
        const shouldRestart = window.confirm(`${label} key was updated. Relaunch CTRL+YOU now so the packaged backend reloads the new key?`)
        if (shouldRestart) {
          await restartDesktopApp()
        } else {
          showNotification('Key saved. You can relaunch later from Settings if the provider still shows old status.')
        }
      } else {
        await refreshEverything({ silent: true })
      }
    } catch (error) {
      showNotification(error.message || `${label} API key is not valid. It was not saved.`, 'error')
    } finally {
      setProviderKeyBusy('')
    }
  }

  async function handleSaveDownloadPolicy() {
    if (downloadPolicyBusy) return
    setDownloadPolicyBusy(true)
    try {
      const saved = await setDownloadAutomationPolicy(downloadPolicy)
      setDownloadPolicyState({
        allow_remote_downloads: Boolean(saved.allow_remote_downloads),
        trusted_domains: Array.isArray(saved.trusted_domains) ? saved.trusted_domains : [],
        max_version_attempts: Number(saved.max_version_attempts) || 5,
        scan_with_defender: Boolean(saved.scan_with_defender),
        check_virustotal: Boolean(saved.check_virustotal),
        virustotal_api_key: String(saved.virustotal_api_key || ''),
      })
      showNotification('Download automation policy saved.')
    } catch (error) {
      showNotification(error.message || 'Could not save download automation policy.', 'error')
    } finally {
      setDownloadPolicyBusy(false)
    }
  }

  async function handleRequestMicrophoneAccess() {
    if (microphoneBusy) return

    if (!window?.navigator?.mediaDevices?.getUserMedia) {
      showNotification('This desktop environment cannot request microphone access directly.', 'error')
      setMicrophonePermission('unavailable')
      return
    }

    setMicrophoneBusy(true)
    try {
      const stream = await window.navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach((track) => track.stop())
      setMicrophonePermission('granted')
      showNotification('Microphone access granted. Try the mic again in chat.')
    } catch (error) {
      setMicrophonePermission(isPermissionDenied(error) ? 'denied' : 'unknown')
      showNotification(
        isPermissionDenied(error)
          ? 'Microphone access is still blocked. Open Microphone Privacy Settings and allow desktop apps.'
          : (error.message || 'Microphone access could not be requested right now.'),
        'error',
      )
    } finally {
      setMicrophoneBusy(false)
    }
  }

  async function handleOpenMicrophoneSettings() {
    try {
      const result = await runAssistantAction('desktop_controls', 'privacy.open_microphone_settings', { approved: true })
      showNotification(result.output || 'Opened Microphone Privacy Settings.')
    } catch (error) {
      showNotification(error.message || 'Could not open Microphone Privacy Settings.', 'error')
    }
  }

  async function handlePreviewVoice(profileValue) {
    const normalizedProfile = normalizeVoiceProfile(profileValue)
    const normalizedEngine = normalizeVoiceEngine(appSettings.voiceEngine)
    const profile = getVoiceProfile(normalizedProfile)
    if (previewBusy === normalizedProfile) {
      stopVoicePreview()
      return
    }

    stopVoicePreview()
    setPreviewBusy(normalizedProfile)

    const finish = () => setPreviewBusy((current) => (current === normalizedProfile ? '' : current))
    const tryBrowserPreview = () => {
      if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
        return false
      }
      const voices = window.speechSynthesis.getVoices?.() || []
      const browserVoice = findPreferredSpeechVoice(voices, normalizedProfile)
      if (!browserVoice) {
        return false
      }
      const utterance = new SpeechSynthesisUtterance(buildVoicePreviewText(normalizedProfile))
      utterance.voice = browserVoice
      if (browserVoice.lang) {
        utterance.lang = browserVoice.lang
      }
      utterance.rate = profile.rate
      utterance.pitch = profile.pitch
      utterance.onend = finish
      utterance.onerror = finish
      window.speechSynthesis.speak(utterance)
      return true
    }

    try {
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        const voices = window.speechSynthesis.getVoices?.() || []
        const browserVoice = findPreferredSpeechVoice(voices, normalizedProfile)
        const shouldUseBrowserFirst = normalizedEngine === 'browser'
          || (Boolean(browserVoice) && normalizedEngine === 'auto' && profile.preferBrowser)
        if (shouldUseBrowserFirst) {
          const utterance = new SpeechSynthesisUtterance(buildVoicePreviewText(normalizedProfile))
          if (browserVoice) {
            utterance.voice = browserVoice
          }
          if (browserVoice?.lang) {
            utterance.lang = browserVoice.lang
          }
          utterance.rate = profile.rate
          utterance.pitch = profile.pitch
          utterance.onend = finish
          utterance.onerror = finish
          window.speechSynthesis.speak(utterance)
          return
        }
      }

      const speech = await synthesizeAssistantSpeech(buildVoicePreviewText(normalizedProfile), {
        provider: normalizedEngine === 'openai' ? 'openai' : assistantPreference,
        voiceProfile: normalizedProfile,
        voiceEngine: normalizedEngine,
      })
      const audio = new Audio(speech.audio_data)
      previewAudioRef.current = audio
      audio.onended = () => {
        if (previewAudioRef.current === audio) {
          previewAudioRef.current = null
        }
        finish()
      }
      audio.onerror = () => {
        if (previewAudioRef.current === audio) {
          previewAudioRef.current = null
        }
        finish()
      }
      await audio.play()
    } catch (error) {
      if (normalizedEngine === 'auto' && tryBrowserPreview()) {
        return
      }
      finish()
      showNotification(error.message || 'Voice preview could not start right now.', 'error')
    }
  }

  const providerMap = assistantStatus.providers || {}
  const voiceEngineStatusMap = assistantStatus.voice_engines || {}
  const shortcutBindings = appSettings.shortcuts || {}
  const selectedVoiceProfile = normalizeVoiceProfile(appSettings.voiceProfile)
  const selectedVoiceEngine = normalizeVoiceEngine(appSettings.voiceEngine)
  const selectedVoiceOption = VOICE_PROFILE_OPTIONS.find((option) => option.value === selectedVoiceProfile) || VOICE_PROFILE_OPTIONS[0]
  const selectedVoiceEngineOption = getVoiceEngineOption(selectedVoiceEngine)
  const selectedVoiceEngineStatus = voiceEngineStatusMap[selectedVoiceEngine] || null
  const microphoneStatusLabel = microphonePermission === 'granted'
    ? 'granted'
    : microphonePermission === 'denied'
      ? 'blocked'
      : microphonePermission === 'prompt'
        ? 'needs prompt'
        : microphonePermission === 'unavailable'
          ? 'unsupported'
          : 'unknown'
  const microphoneStatusTone = microphonePermission === 'granted'
    ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
    : microphonePermission === 'denied'
      ? 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FFB3B3]'
      : 'border-[#1E2433] bg-[#121722] text-[#8892A4]'

  return (
    <div className="fixed inset-0 z-[180] flex items-center justify-center overflow-hidden bg-[#03060B]/82 p-4 backdrop-blur-sm">
      <div className="flex max-h-[90vh] w-full max-w-[1180px] flex-col overflow-hidden rounded-[30px] border border-[#1A2432] bg-[linear-gradient(180deg,rgba(12,16,24,0.98),rgba(8,11,18,0.98))] shadow-[0_30px_100px_rgba(0,0,0,0.45)]">
        <div className="flex items-start justify-between gap-4 border-b border-[#1E2433] px-5 py-5">
          <div>
            <div className="text-[10px] font-mono tracking-[0.24em] text-[#4F8CFF]">// SETTINGS</div>
            <div className="mt-1 text-xl font-semibold tracking-tight text-[#E8ECF4]">Workspace preferences</div>
            <div className="mt-1 text-[12px] leading-relaxed text-[#6D7A90]">
              Choose how the app launches, which assistant engine it prefers, and what is connected right now.
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleRelaunchApp}
              disabled={relaunchBusy}
              className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#4F8CFF]/35 hover:text-[#B6D3FF] disabled:cursor-not-allowed disabled:opacity-50"
              title="Relaunch CTRL+YOU"
            >
              <RefreshCw size={16} className={relaunchBusy ? 'animate-spin' : ''} />
            </button>
            <button
              onClick={onClose}
              className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
              title="Close settings"
            >
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="grid min-h-0 flex-1 grid-cols-1 gap-5 overflow-y-auto overflow-x-hidden p-5 xl:grid-cols-[minmax(0,1.02fr)_minmax(360px,0.98fr)]">
          <div className="min-w-0 space-y-4">
            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#00F5D4]">
                <Settings2 size={12} /> APP BEHAVIOR
              </div>

              <SettingRow
                label="Run at startup"
                desc="Create or remove a Windows Startup entry that launches CTRL+YOU when you sign in."
              >
                <button
                  onClick={handleAutoStartToggle}
                  disabled={autostartBusy}
                  className={`inline-flex min-w-[108px] items-center justify-center gap-2 rounded-xl border px-3 py-2 text-[11px] font-mono transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                    autostartEnabled
                      ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                      : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#2A3244] hover:text-[#E8ECF4]'
                  }`}
                >
                  {autostartBusy ? <Loader2 size={12} className="animate-spin" /> : null}
                  {autostartEnabled ? 'Enabled' : 'Disabled'}
                </button>
              </SettingRow>

              <SettingRow
                label="Default mode"
                desc="Choose which page opens first when you launch the app."
              >
                <label className="relative rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#8892A4]">
                  <select
                    value={appSettings.defaultRoute}
                    onChange={(event) => updateAppSettings({ defaultRoute: event.target.value })}
                    className="appearance-none bg-transparent pr-4 outline-none text-[#E8ECF4]"
                  >
                    {DEFAULT_MODE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value} className="bg-[#121722] text-[#E8ECF4]">
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
              </SettingRow>

              <SettingRow
                label="Start with sidebar collapsed"
                desc="Open the app in the compact rail layout by default. You can still expand it instantly with the sidebar button or shortcut."
              >
                <button
                  onClick={() => updateAppSettings({ sidebarStartupCollapsed: appSettings.sidebarStartupCollapsed === false })}
                  className={`inline-flex min-w-[108px] items-center justify-center gap-2 rounded-xl border px-3 py-2 text-[11px] font-mono transition-colors ${
                    appSettings.sidebarStartupCollapsed !== false
                      ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                      : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#2A3244] hover:text-[#E8ECF4]'
                  }`}
                >
                  {appSettings.sidebarStartupCollapsed !== false ? 'Collapsed' : 'Expanded'}
                </button>
              </SettingRow>

              <SettingRow
                label="Default assistant engine"
                desc="This stays selected for chat unless you change it again in the composer."
              >
                <label className="relative rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#8892A4]">
                  <select
                    value={assistantPreference}
                    onChange={(event) => setAssistantPreference(event.target.value)}
                    className="appearance-none bg-transparent pr-4 outline-none text-[#E8ECF4]"
                  >
                    <option value="auto" className="bg-[#121722] text-[#E8ECF4]">Auto</option>
                    <option value="online_db" className="bg-[#121722] text-[#E8ECF4]">Online DB</option>
                    <option value="openai" className="bg-[#121722] text-[#E8ECF4]">OpenAI</option>
                    <option value="gemini" className="bg-[#121722] text-[#E8ECF4]">Gemini</option>
                    <option value="local" className="bg-[#121722] text-[#E8ECF4]">Local</option>
                  </select>
                </label>
              </SettingRow>

              <SettingRow
                label="Voice generation engine"
                desc="Choose which speech engine should power reply audio. Auto will try local high-quality engines first, then fall back cleanly."
              >
                <label className="relative rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#8892A4]">
                  <select
                    value={selectedVoiceEngine}
                    onChange={(event) => updateAppSettings({ voiceEngine: event.target.value })}
                    className="appearance-none bg-transparent pr-4 outline-none text-[#E8ECF4]"
                  >
                    {VOICE_ENGINE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value} className="bg-[#121722] text-[#E8ECF4]">
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
              </SettingRow>

              <SettingRow
                label="Selected voice preset"
                desc="Choose the voice gallery preset below, then preview it or keep it as the default reply sound."
              >
                <label className="relative rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#8892A4]">
                  <select
                    value={selectedVoiceProfile}
                    onChange={(event) => updateAppSettings({ voiceProfile: event.target.value })}
                    className="appearance-none bg-transparent pr-4 outline-none text-[#E8ECF4]"
                  >
                    {VOICE_PROFILE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value} className="bg-[#121722] text-[#E8ECF4]">
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
              </SettingRow>
            </section>

            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#4F8CFF]">
                <Keyboard size={12} /> KEYBOARD SHORTCUTS
              </div>

              <div className="rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-4 space-y-3">
                <div className="text-[11px] leading-relaxed text-[#6D7A90]">
                  Rebind navigation shortcuts in the same order as the left pane. Defaults run top-to-bottom from `Ctrl+1` through `Ctrl+9`, sidebar toggle on `Ctrl+\``, screenshot capture on `Ctrl+U`, Settings on `Ctrl+Shift+S`, Voice Replies on `Ctrl+Shift+R`, and Read Last Response on `Ctrl+Alt+R`.
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  {SHORTCUT_ITEMS.map((item) => (
                    <label key={item.key} className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3">
                      <div className="text-[11px] text-[#E8ECF4]">{item.label}</div>
                      <div className="mt-1 text-[10px] font-mono text-[#4A5568]">
                        {item.key === 'capture'
                          ? 'Capture and analyze the active window in the desktop app.'
                          : item.key === 'sidebarToggle'
                            ? 'Collapse or expand the left navigation rail.'
                            : item.key === 'settings'
                              ? 'Open workspace preferences from anywhere in the app.'
                              : item.key === 'voiceRepliesToggle'
                                ? 'Turn assistant voice replies on or off from anywhere in the app.'
                                : item.key === 'readLastResponse'
                                  ? 'Read the latest assistant reply aloud with the selected voice.'
                                  : 'Jump straight to this workspace.'}
                      </div>
                      <select
                        value={shortcutBindings[item.key] || ''}
                        onChange={(event) => updateShortcutBinding(item.key, event.target.value)}
                        className="mt-3 w-full appearance-none rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none"
                      >
                        {SHORTCUT_OPTIONS.map((option) => (
                          <option key={`${item.key}-${option}`} value={option} className="bg-[#121722] text-[#E8ECF4]">
                            {formatShortcutOption(option)}
                          </option>
                        ))}
                      </select>
                    </label>
                  ))}
                </div>
              </div>
            </section>

            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#8BD3FF]">
                <Globe2 size={12} /> DOWNLOAD AUTOMATION
              </div>

              <div className="rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-4 space-y-3">
                <div className="text-[11px] leading-relaxed text-[#6D7A90]">
                  This policy controls which domains can be trusted for future guided-download helpers, how many DLL versions can be tried, and whether Defender or VirusTotal checks run before a candidate is deployed beside an EXE.
                </div>

                <SettingRow
                  label="Allow remote guided downloads"
                  desc="Keep this off unless you want future guided helpers to use your trusted-domain allowlist for remote downloads. Local candidate ZIP testing still works even when this is off."
                >
                  <button
                    onClick={() => setDownloadPolicyState((prev) => ({ ...prev, allow_remote_downloads: !prev.allow_remote_downloads }))}
                    className={`inline-flex min-w-[108px] items-center justify-center gap-2 rounded-xl border px-3 py-2 text-[11px] font-mono transition-colors ${
                      downloadPolicy.allow_remote_downloads
                        ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                        : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#2A3244] hover:text-[#E8ECF4]'
                    }`}
                  >
                    {downloadPolicy.allow_remote_downloads ? 'Enabled' : 'Disabled'}
                  </button>
                </SettingRow>

                <SettingRow
                  label="Trusted download domains"
                  desc="Comma-separated hostnames that future guided download helpers may trust after your approval, for example `www.dll-files.com, download.microsoft.com`."
                >
                  <input
                    value={downloadPolicy.trusted_domains.join(', ')}
                    onChange={(event) => setDownloadPolicyState((prev) => ({
                      ...prev,
                      trusted_domains: event.target.value.split(',').map((item) => item.trim()).filter(Boolean),
                    }))}
                    className="w-full min-w-[180px] max-w-[260px] rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none"
                    placeholder="www.dll-files.com"
                  />
                </SettingRow>

                <SettingRow
                  label="Max version attempts"
                  desc="Limit how many DLL builds Guided Fix may test before it stops and restores the original file."
                >
                  <input
                    type="number"
                    min="1"
                    max="5"
                    value={downloadPolicy.max_version_attempts}
                    onChange={(event) => setDownloadPolicyState((prev) => ({
                      ...prev,
                      max_version_attempts: Math.max(1, Math.min(5, Number(event.target.value) || 1)),
                    }))}
                    className="w-[88px] max-w-full rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none"
                  />
                </SettingRow>

                <div className="grid gap-3 sm:grid-cols-2">
                  <SettingRow
                    label="Windows Defender scan"
                    desc="Run a Defender custom scan on each candidate file before it is copied beside the EXE."
                  >
                    <button
                      onClick={() => setDownloadPolicyState((prev) => ({ ...prev, scan_with_defender: !prev.scan_with_defender }))}
                      className={`inline-flex min-w-[108px] items-center justify-center gap-2 rounded-xl border px-3 py-2 text-[11px] font-mono transition-colors ${
                        downloadPolicy.scan_with_defender
                          ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                          : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#2A3244] hover:text-[#E8ECF4]'
                      }`}
                    >
                      {downloadPolicy.scan_with_defender ? 'Enabled' : 'Disabled'}
                    </button>
                  </SettingRow>

                  <SettingRow
                    label="VirusTotal hash lookup"
                    desc="Check the file hash against VirusTotal before deployment when an API key is configured."
                  >
                    <button
                      onClick={() => setDownloadPolicyState((prev) => ({ ...prev, check_virustotal: !prev.check_virustotal }))}
                      className={`inline-flex min-w-[108px] items-center justify-center gap-2 rounded-xl border px-3 py-2 text-[11px] font-mono transition-colors ${
                        downloadPolicy.check_virustotal
                          ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                          : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#2A3244] hover:text-[#E8ECF4]'
                      }`}
                    >
                      {downloadPolicy.check_virustotal ? 'Enabled' : 'Disabled'}
                    </button>
                  </SettingRow>
                </div>

                <SettingRow
                  label="VirusTotal API key"
                  desc="Optional. If you leave this empty, Guided Fix skips VirusTotal and only uses Defender."
                >
                  <input
                    type="password"
                    value={downloadPolicy.virustotal_api_key}
                    onChange={(event) => setDownloadPolicyState((prev) => ({ ...prev, virustotal_api_key: event.target.value }))}
                    className="w-full min-w-[180px] max-w-[260px] rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none"
                    placeholder="VT API key"
                  />
                </SettingRow>

                <div className="flex items-center justify-end">
                  <button
                    onClick={handleSaveDownloadPolicy}
                    disabled={downloadPolicyBusy}
                    className="inline-flex items-center gap-2 rounded-xl border border-[#4F8CFF]/30 bg-[#4F8CFF]/10 px-3 py-2 text-[11px] font-mono text-[#B6D3FF] transition-colors hover:bg-[#4F8CFF]/20 disabled:opacity-50"
                  >
                    {downloadPolicyBusy ? <Loader2 size={12} className="animate-spin" /> : null}
                    Save policy
                  </button>
                </div>
              </div>
            </section>

            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#FFD166]">
                <ShieldCheck size={12} /> SYSTEM STATUS
              </div>

              <div className="rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-medium text-[#E8ECF4]">Backend connection</div>
                    <div className="mt-1 text-[11px] leading-relaxed text-[#6D7A90]">
                      This is the local app backend. It is not the same thing as a live model provider or remote API status.
                    </div>
                  </div>
                  <div className={`rounded-full border px-3 py-1 text-[10px] font-mono ${
                    backendStatus.online
                      ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                      : 'border-[#FF4D4D]/30 bg-[#FF4D4D]/10 text-[#FFB3B3]'
                  }`}
                  >
                    {backendStatus.online ? 'online' : 'offline'}
                  </div>
                </div>

                {autostartTarget && (
                  <div className="mt-3 rounded-xl border border-[#1E2433] bg-[#0B1017] px-3 py-2 text-[10px] font-mono text-[#4A5568]">
                    Startup target: {autostartTarget}
                  </div>
                )}
              </div>
            </section>

            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#B7FFF5]">
                <Mic size={12} /> MICROPHONE
              </div>

              <div className="rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-4 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-sm font-medium text-[#E8ECF4]">Voice input permission</div>
                    <div className="mt-1 text-[11px] leading-relaxed text-[#6D7A90]">
                      Use this to trigger the real mic permission prompt or jump straight to Windows microphone privacy settings if chat keeps showing permission denied.
                    </div>
                  </div>
                  <div className={`rounded-full border px-3 py-1 text-[10px] font-mono ${microphoneStatusTone}`}>
                    {microphoneStatusLabel}
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={handleRequestMicrophoneAccess}
                    disabled={microphoneBusy}
                    className="inline-flex items-center gap-2 rounded-xl border border-[#06D6A0]/30 bg-[#06D6A0]/10 px-3 py-2 text-[11px] font-mono text-[#9BF1D0] transition-colors hover:bg-[#06D6A0]/20 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {microphoneBusy ? <Loader2 size={12} className="animate-spin" /> : <Mic size={12} />}
                    Request mic access
                  </button>

                  <button
                    onClick={handleOpenMicrophoneSettings}
                    className="inline-flex items-center gap-2 rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
                  >
                    <Settings2 size={12} />
                    Open Mic Settings
                  </button>
                </div>
              </div>
            </section>

            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#B7FFF5]">
                <Sparkles size={12} /> ACCOUNT AND PROVIDERS
              </div>

              <div className="grid gap-3">
                <ProviderStatusCard title="Online DB" status={providerMap.online_db || assistantStatus} selected={assistantPreference === 'online_db'} />
                <ProviderStatusCard title="OpenAI" status={providerMap.openai || assistantStatus} selected={assistantPreference === 'openai'}>
                  <ProviderKeyCard
                    provider="openai"
                    title="OpenAI"
                    keyInfo={providerKeys.providers?.openai}
                    draft={providerKeyDrafts.openai}
                    busy={providerKeyBusy === 'openai'}
                    onDraftChange={updateProviderKeyDraft}
                    onPaste={handlePasteProviderKey}
                    onSave={(provider) => handleSaveProviderKey(provider)}
                    onClear={(provider) => handleSaveProviderKey(provider, true)}
                  />
                </ProviderStatusCard>
                <ProviderStatusCard title="Gemini" status={providerMap.gemini || assistantStatus} selected={assistantPreference === 'gemini'}>
                  <ProviderKeyCard
                    provider="gemini"
                    title="Gemini"
                    keyInfo={providerKeys.providers?.gemini}
                    draft={providerKeyDrafts.gemini}
                    busy={providerKeyBusy === 'gemini'}
                    onDraftChange={updateProviderKeyDraft}
                    onPaste={handlePasteProviderKey}
                    onSave={(provider) => handleSaveProviderKey(provider)}
                    onClear={(provider) => handleSaveProviderKey(provider, true)}
                  />
                </ProviderStatusCard>
                <ProviderStatusCard title="Local" status={{ message: 'Local commands, local rules, and local fixes stay available even without remote providers.' }} selected={assistantPreference === 'local' || assistantStatus.provider === 'local'} />
              </div>

              {providerKeys.config_path ? (
                <div className="rounded-xl border border-[#1E2433] bg-[#0B1017] px-3 py-2 text-[10px] font-mono text-[#4A5568]">
                  API config: {providerKeys.config_path}
                </div>
              ) : null}
            </section>
          </div>

          <div className="min-w-0 space-y-4">
            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#FFD6A5]">
                <Volume2 size={12} /> VOICE REPLIES
              </div>

              <div className="rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-4 space-y-3">
                <div className="rounded-2xl border border-[#00F5D4]/18 bg-[#081018] px-4 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-sm font-medium text-[#E8ECF4]">{selectedVoiceOption.label}</div>
                      <div className="mt-1 text-[10px] font-mono text-[#4A5568]">
                        {selectedVoiceOption.group} | {selectedVoiceEngineOption.label}
                      </div>
                    </div>
                    <span className="rounded-full border border-[#00F5D4]/30 bg-[#00F5D4]/10 px-3 py-1 text-[10px] font-mono text-[#9BF1D0]">
                      active
                    </span>
                  </div>
                  <div className="mt-2 text-[11px] leading-relaxed text-[#6D7A90]">
                    {selectedVoiceOption.description}
                  </div>
                  <div className="mt-2 text-[11px] leading-relaxed text-[#8892A4]">
                    {selectedVoiceEngineOption.description}
                  </div>
                  {selectedVoiceEngineStatus?.message ? (
                    <div className={`mt-3 rounded-xl border px-3 py-2 text-[11px] leading-relaxed ${
                      selectedVoiceEngineStatus.available
                        ? 'border-[#06D6A0]/20 bg-[#06D6A0]/10 text-[#9BF1D0]'
                        : 'border-[#FFD166]/20 bg-[#FFD166]/10 text-[#FFD166]'
                    }`}
                    >
                      {selectedVoiceEngineStatus.message}
                    </div>
                  ) : null}
                </div>

                <div className="text-[11px] leading-relaxed text-[#6D7A90]">
                  Choose from the voice gallery below. These are original presets and genre-inspired styles, not cloned celebrity or movie-character voices.
                </div>

                <div className="grid gap-3 xl:grid-cols-2">
                  {VOICE_PROFILE_OPTIONS.map((option) => {
                    const selected = option.value === selectedVoiceProfile
                    const previewing = previewBusy === option.value
                    return (
                      <div
                        key={option.value}
                        className={`rounded-2xl border px-3 py-3 ${
                          selected
                            ? 'border-[#4F8CFF]/35 bg-[#122033]'
                            : 'border-[#1E2433] bg-[#0E121A]'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <div className="text-sm font-medium text-[#E8ECF4]">{option.label}</div>
                            <div className="mt-1 text-[10px] font-mono text-[#4A5568]">{option.group}</div>
                          </div>
                          {selected ? (
                            <span className="inline-flex items-center gap-1 rounded-full border border-[#06D6A0]/30 bg-[#06D6A0]/10 px-2 py-1 text-[10px] font-mono text-[#9BF1D0]">
                              <Check size={10} />
                              selected
                            </span>
                          ) : null}
                        </div>

                        <div className="mt-2 text-[11px] leading-relaxed text-[#6D7A90]">
                          {option.description}
                        </div>

                        <div className="mt-3 flex flex-wrap gap-2">
                          <button
                            onClick={() => updateAppSettings({ voiceProfile: option.value })}
                            className={`inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-[11px] font-mono transition-colors ${
                              selected
                                ? 'border-[#06D6A0]/30 bg-[#06D6A0]/10 text-[#9BF1D0]'
                                : 'border-[#1E2433] bg-[#121722] text-[#8892A4] hover:border-[#2A3244] hover:text-[#E8ECF4]'
                            }`}
                          >
                            {selected ? <Check size={12} /> : <Volume2 size={12} />}
                            {selected ? 'Using this voice' : 'Use voice'}
                          </button>

                          <button
                            onClick={() => handlePreviewVoice(option.value)}
                            disabled={Boolean(previewBusy && previewBusy !== option.value)}
                            className="inline-flex items-center gap-2 rounded-xl border border-[#4F8CFF]/30 bg-[#4F8CFF]/10 px-3 py-2 text-[11px] font-mono text-[#B6D3FF] transition-colors hover:bg-[#4F8CFF]/20 disabled:opacity-50"
                          >
                            {previewing ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
                            {previewing ? 'Playing sample' : 'Preview'}
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            </section>

          </div>
        </div>
      </div>
    </div>
  )
}
