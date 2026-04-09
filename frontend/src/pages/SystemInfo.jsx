import React, { useEffect, useState } from 'react'
import { Monitor, Cpu, HardDrive, Globe, Package, RefreshCw, CheckCircle, XCircle } from 'lucide-react'
import { getSystemInfo } from '../utils/api'

function InfoRow({ label, value, mono = true }) {
  return (
    <div className="flex items-center justify-between py-2 border-b border-[#1E2433] last:border-0">
      <span className="text-xs text-[#8892A4]">{label}</span>
      <span className={`text-xs text-[#E8ECF4] ${mono ? 'font-mono' : ''}`}>{value}</span>
    </div>
  )
}

export default function SystemInfo() {
  const [info, setInfo] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function refresh() {
    setLoading(true)
    try {
      const data = await getSystemInfo()
      setInfo(data)
      setError('')
    } catch (err) {
      setError(err.message || 'Unable to load system information')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  if (!info && loading) {
    return <div className="card p-6 text-sm font-mono text-[#4A5568]">Loading system information...</div>
  }

  if (!info) {
    return (
      <div className="card p-6 text-sm font-mono text-[#FF4D4D]">
        {error || 'System information is not available.'}
      </div>
    )
  }

  return (
    <div className="space-y-5 animate-fade-in max-w-4xl">
      <div className="flex items-center justify-between">
        <div className="text-[10px] font-mono text-[#00F5D4]">// SYSTEM INFORMATION</div>
        <button
          onClick={refresh}
          className="flex items-center gap-1.5 text-[10px] font-mono text-[#4A5568] hover:text-[#8892A4] transition-colors"
        >
          <RefreshCw size={11} className={loading ? 'animate-spin' : ''} />
          Refresh
        </button>
      </div>

      {error && <div className="card px-4 py-3 text-xs font-mono text-[#FF4D4D] border-[#FF4D4D]/20">{error}</div>}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="card p-4">
          <div className="flex items-center gap-2 mb-3">
            <Monitor size={13} className="text-[#3B82F6]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Operating System</span>
          </div>
          <InfoRow label="OS" value={info.os.name} />
          <InfoRow label="Kernel" value={info.os.kernel} />
          <InfoRow label="Arch" value={info.os.arch} />
          <InfoRow label="Uptime" value={info.os.uptime} />
        </div>

        <div className="card p-4">
          <div className="flex items-center gap-2 mb-3">
            <Cpu size={13} className="text-[#A855F7]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Processor</span>
          </div>
          <InfoRow label="Model" value={info.cpu.model} mono={false} />
          <InfoRow label="Cores" value={`${info.cpu.cores} cores / ${info.cpu.threads} threads`} />
          <InfoRow label="Freq" value={info.cpu.freq} />
          <InfoRow label="Usage" value={`${info.cpu.usage_percent || 0}%`} />
        </div>

        <div className="card p-4">
          <div className="flex items-center gap-2 mb-3">
            <HardDrive size={13} className="text-[#FFD166]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Memory</span>
          </div>
          <InfoRow label="Total" value={info.memory.total} />
          <InfoRow label="Used" value={info.memory.used} />
          <InfoRow label="Free" value={info.memory.free} />
          <div className="mt-3 h-1.5 bg-[#1E2433] rounded-full overflow-hidden">
            <div
              className="h-full rounded-full bg-[#FFD166] transition-all duration-700"
              style={{ width: `${info.memory.percent}%`, boxShadow: '0 0 8px rgba(255,209,102,0.5)' }}
            />
          </div>
          <div className="text-[10px] text-[#4A5568] font-mono mt-1 text-right">{info.memory.percent}% used</div>
        </div>

        <div className="card p-4">
          <div className="flex items-center gap-2 mb-3">
            <Globe size={13} className="text-[#06D6A0]" />
            <span className="text-xs font-display font-semibold text-[#E8ECF4]">Environment</span>
          </div>
          {info.env.map(({ key, value }) => (
            <InfoRow key={key} label={key} value={value} />
          ))}
        </div>
      </div>

      <div>
        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">INSTALLED RUNTIMES</div>
        <div className="card overflow-hidden">
          <div className="grid grid-cols-2 md:grid-cols-4">
            {info.runtime.map((runtime, index) => (
              <div
                key={runtime.name}
                className={`flex items-center gap-3 px-4 py-3 ${index % 4 !== 3 ? 'border-r border-[#1E2433]' : ''} ${index < info.runtime.length - 4 ? 'border-b border-[#1E2433]' : ''}`}
              >
                {runtime.status === 'ok'
                  ? <CheckCircle size={12} className="text-[#06D6A0] flex-shrink-0" />
                  : <XCircle size={12} className="text-[#FF4D4D] flex-shrink-0" />
                }
                <div>
                  <div className="text-xs text-[#E8ECF4]">{runtime.name}</div>
                  <div className="text-[10px] font-mono text-[#4A5568]">{runtime.version}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div>
        <div className="text-[10px] font-mono text-[#4A5568] tracking-widest mb-3">KEY PACKAGES</div>
        <div className="card overflow-hidden">
          {info.npm_packages.map((pkg, index) => (
            <div key={pkg.name} className={`flex items-center justify-between px-4 py-2.5 ${index < info.npm_packages.length - 1 ? 'border-b border-[#1E2433]' : ''}`}>
              <div className="flex items-center gap-2">
                <Package size={11} className="text-[#3B82F6]" />
                <span className="text-xs font-mono text-[#E8ECF4]">{pkg.name}</span>
              </div>
              <span className="text-[10px] font-mono text-[#4A5568]">v{pkg.version}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
