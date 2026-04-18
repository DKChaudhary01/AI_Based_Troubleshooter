import React, { useEffect, useRef, useState } from 'react'
import { Check, Globe2, Keyboard, Loader2, Mic, Play, Settings2, ShieldCheck, Sparkles, UserCircle2, Volume2, X } from 'lucide-react'
import {
  getAutoStartStatus,
  getDownloadAutomationPolicy,
  runAssistantAction,
  setAutoStartEnabled,
  setDownloadAutomationPolicy,
  synthesizeAssistantSpeech,
} from '../utils/api'
import { useApp } from '../utils/AppContext'
import {
  buildVoicePreviewText,
  findPreferredSpeechVoice,
  getVoiceProfile,
  VOICE_PROFILE_OPTIONS,
  normalizeVoiceProfile,
} from '../utils/voiceProfiles'

const DEFAULT_MODE_OPTIONS = [
  { value: '/chat', label: 'Assistant' },
  { value: '/analyzer', label: 'Analyzer' },
  { value: '/autofix', label: 'Guided Fix' },
  { value: '/system', label: 'System' },
  { value: '/history', label: 'History' },
  { value: '/dashboard', label: 'Dashboard' },
  { value: '/optimizer', label: 'Optimizer' },
]

const SHORTCUT_OPTIONS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0', 'u', 'i', 'o', 'p']
const SHORTCUT_ITEMS = [
  ...DEFAULT_MODE_OPTIONS.map((option) => ({ key: option.value, label: option.label })),
  { key: 'capture', label: 'Screenshot Capture' },
]

function isPermissionDenied(error) {
  const text = String(error?.message || error || '').toLowerCase()
  return text.includes('permission denied') || text.includes('notallowederror') || text.includes('denied')
}

function SettingRow({ label, desc, children }) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-3">
      <div className="min-w-0">
        <div className="text-sm font-medium text-[#E8ECF4]">{label}</div>
        <div className="mt-1 text-[11px] leading-relaxed text-[#6D7A90]">{desc}</div>
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  )
}

function ProviderStatusCard({ title, status, selected }) {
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
    </div>
  )
}

export default function SettingsModal({ open, onClose, appSettings, updateAppSettings, updateShortcutBinding }) {
  const { assistantPreference, assistantStatus, setAssistantPreference, showNotification, backendStatus } = useApp()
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
    const profile = getVoiceProfile(normalizedProfile)
    if (previewBusy === normalizedProfile) {
      stopVoicePreview()
      return
    }

    stopVoicePreview()
    setPreviewBusy(normalizedProfile)

    const finish = () => setPreviewBusy((current) => (current === normalizedProfile ? '' : current))

    try {
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        const voices = window.speechSynthesis.getVoices?.() || []
        const browserVoice = findPreferredSpeechVoice(voices, normalizedProfile)
        if (browserVoice && (profile.preferBrowser || assistantPreference !== 'openai')) {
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
          return
        }
      }

      const speech = await synthesizeAssistantSpeech(buildVoicePreviewText(normalizedProfile), {
        provider: 'openai',
        voiceProfile: normalizedProfile,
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
      finish()
      showNotification(error.message || 'Voice preview could not start right now.', 'error')
    }
  }

  const providerMap = assistantStatus.providers || {}
  const shortcutBindings = appSettings.shortcuts || {}
  const selectedVoiceProfile = normalizeVoiceProfile(appSettings.voiceProfile)
  const selectedVoiceOption = VOICE_PROFILE_OPTIONS.find((option) => option.value === selectedVoiceProfile) || VOICE_PROFILE_OPTIONS[0]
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
    <div className="fixed inset-0 z-[180] flex items-center justify-center bg-[#03060B]/82 p-5 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-[880px] flex-col overflow-hidden rounded-[30px] border border-[#1A2432] bg-[linear-gradient(180deg,rgba(12,16,24,0.98),rgba(8,11,18,0.98))] shadow-[0_30px_100px_rgba(0,0,0,0.45)]">
        <div className="flex items-start justify-between gap-4 border-b border-[#1E2433] px-5 py-5">
          <div>
            <div className="text-[10px] font-mono tracking-[0.24em] text-[#4F8CFF]">// SETTINGS</div>
            <div className="mt-1 text-xl font-semibold tracking-tight text-[#E8ECF4]">Workspace preferences</div>
            <div className="mt-1 text-[12px] leading-relaxed text-[#6D7A90]">
              Choose how the app launches, which assistant engine it prefers, and what is connected right now.
            </div>
          </div>

          <button
            onClick={onClose}
            className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1E2433] bg-[#10141D] text-[#8892A4] transition-colors hover:border-[#2A3244] hover:text-[#E8ECF4]"
            title="Close settings"
          >
            <X size={16} />
          </button>
        </div>

        <div className="grid min-h-0 flex-1 gap-5 overflow-y-auto p-5 lg:grid-cols-[1.05fr_0.95fr]">
          <div className="space-y-4">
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
                    <option value="openai" className="bg-[#121722] text-[#E8ECF4]">OpenAI</option>
                    <option value="gemini" className="bg-[#121722] text-[#E8ECF4]">Gemini</option>
                    <option value="local" className="bg-[#121722] text-[#E8ECF4]">Local</option>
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
                  Rebind navigation shortcuts, including the new optimizer workspace on `Ctrl+7`, plus the screenshot capture shortcut used by `Ctrl+U` by default.
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  {SHORTCUT_ITEMS.map((item) => (
                    <label key={item.key} className="rounded-2xl border border-[#1E2433] bg-[#0E121A] px-3 py-3">
                      <div className="text-[11px] text-[#E8ECF4]">{item.label}</div>
                      <div className="mt-1 text-[10px] font-mono text-[#4A5568]">
                        {item.key === 'capture' ? 'Capture and analyze the active window in the desktop app.' : 'Jump straight to this workspace.'}
                      </div>
                      <select
                        value={shortcutBindings[item.key] || ''}
                        onChange={(event) => updateShortcutBinding(item.key, event.target.value)}
                        className="mt-3 w-full appearance-none rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none"
                      >
                        {SHORTCUT_OPTIONS.map((option) => (
                          <option key={`${item.key}-${option}`} value={option} className="bg-[#121722] text-[#E8ECF4]">
                            Ctrl+{option.toUpperCase()}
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
                    className="w-[260px] rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none"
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
                    className="w-[88px] rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none"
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
                    className="w-[260px] rounded-xl border border-[#1E2433] bg-[#121722] px-3 py-2 text-[11px] font-mono text-[#E8ECF4] outline-none"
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
          </div>

          <div className="space-y-4">
            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#FFD6A5]">
                <Volume2 size={12} /> VOICE REPLIES
              </div>

              <div className="rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-4 space-y-3">
                <div className="rounded-2xl border border-[#00F5D4]/18 bg-[#081018] px-4 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-sm font-medium text-[#E8ECF4]">{selectedVoiceOption.label}</div>
                      <div className="mt-1 text-[10px] font-mono text-[#4A5568]">{selectedVoiceOption.group}</div>
                    </div>
                    <span className="rounded-full border border-[#00F5D4]/30 bg-[#00F5D4]/10 px-3 py-1 text-[10px] font-mono text-[#9BF1D0]">
                      active
                    </span>
                  </div>
                  <div className="mt-2 text-[11px] leading-relaxed text-[#6D7A90]">
                    {selectedVoiceOption.description}
                  </div>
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

            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#B7FFF5]">
                <Sparkles size={12} /> ACCOUNT AND PROVIDERS
              </div>

              <div className="grid gap-3">
                <ProviderStatusCard title="OpenAI" status={providerMap.openai || assistantStatus} selected={assistantPreference === 'openai'} />
                <ProviderStatusCard title="Gemini" status={providerMap.gemini || assistantStatus} selected={assistantPreference === 'gemini'} />
                <ProviderStatusCard title="Local" status={{ message: 'Local commands, local rules, and local fixes stay available even without remote providers.' }} selected={assistantPreference === 'local' || assistantStatus.provider === 'local'} />
              </div>
            </section>

            <section className="space-y-3">
              <div className="flex items-center gap-2 text-[10px] font-mono tracking-[0.22em] text-[#4F8CFF]">
                <UserCircle2 size={12} /> PROFILE
              </div>

              <div className="rounded-2xl border border-[#1E2433] bg-[#10141D] px-4 py-4">
                <div className="text-sm font-medium text-[#E8ECF4]">Current workspace user</div>
                <div className="mt-2 text-[11px] leading-relaxed text-[#6D7A90]">
                  Provider credentials are detected from your local desktop environment. OpenAI and Gemini availability shown above depends on the keys you already configured for this machine.
                </div>
              </div>
            </section>
          </div>
        </div>
      </div>
    </div>
  )
}
