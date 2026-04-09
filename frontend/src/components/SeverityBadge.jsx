import React from 'react'
import { AlertTriangle, AlertCircle, Info, CheckCircle } from 'lucide-react'

const SEVERITY_CONFIG = {
  critical: { label: 'Critical', icon: AlertCircle,   cls: 'badge-critical' },
  warning:  { label: 'Warning',  icon: AlertTriangle, cls: 'badge-warning'  },
  info:     { label: 'Info',     icon: Info,           cls: 'badge-info'     },
  success:  { label: 'Resolved', icon: CheckCircle,   cls: 'badge-success'  },
}

/**
 * SeverityBadge – shows a coloured pill for error severity.
 * @param {'critical'|'warning'|'info'|'success'} severity
 * @param {boolean} showIcon
 * @param {'sm'|'md'} size
 */
export default function SeverityBadge({ severity = 'info', showIcon = true, size = 'sm' }) {
  const config = SEVERITY_CONFIG[severity] || SEVERITY_CONFIG.info
  const Icon = config.icon

  return (
    <span className={`inline-flex items-center gap-1 rounded-full font-mono font-medium ${config.cls}
      ${size === 'sm' ? 'text-[10px] px-2 py-0.5' : 'text-xs px-2.5 py-1'}`}
    >
      {showIcon && <Icon size={size === 'sm' ? 10 : 12} />}
      {config.label}
    </span>
  )
}
