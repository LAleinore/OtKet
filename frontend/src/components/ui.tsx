import { AnimatePresence, motion } from 'framer-motion';
import { X } from 'lucide-react';
import type { ReactNode } from 'react';
import { useT } from '../i18n';
import { SEVERITY_COLOR, statusColor } from '../utils/format';

export function StatusBadge({ status, size = 'sm' }: { status: string | null | undefined; size?: 'sm' | 'lg' }) {
  const t = useT();
  const s = status ?? 'NORMAL';
  const c = statusColor(s);
  return (
    <span
      className={`chip ${size === 'lg' ? 'px-2.5 py-1 text-xs' : ''}`}
      style={{ color: c, background: `${c}1f`, boxShadow: `inset 0 0 0 1px ${c}55` }}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${s === 'CRITICAL' || s === 'EMERGENCY' ? 'blink' : ''}`} style={{ background: c }} />
      {t(`status.${s}`)}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  const t = useT();
  const c = SEVERITY_COLOR[severity] ?? '#94A7BC';
  return (
    <span className="chip" style={{ color: c, background: `${c}1a`, boxShadow: `inset 0 0 0 1px ${c}50` }}>
      {t(`sev.${severity}`)}
    </span>
  );
}

export function IncidentStatusBadge({ status }: { status: string }) {
  const t = useT();
  const map: Record<string, string> = { ACTIVE: '#FF4B4B', ACKNOWLEDGED: '#FFBD45', RESOLVED: '#21C98B' };
  const c = map[status] ?? '#94A7BC';
  return (
    <span className="chip" style={{ color: c, background: `${c}14`, boxShadow: `inset 0 0 0 1px ${c}40` }}>
      {t(`inc.${status}`)}
    </span>
  );
}

export function SimTag() {
  const t = useT();
  return <span className="chip bg-cyan/10 text-cyan ring-1 ring-inset ring-cyan/30">{t('common.simulatedTag')}</span>;
}

export function Card({ title, actions, children, className = '', bodyClass = 'p-5' }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; bodyClass?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-header">
          <h2 className="card-title">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-[22px] font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="flex min-h-[90px] items-center justify-center px-4 py-8 text-center text-sm text-muted">{children}</div>;
}

export function Drawer({ open, onClose, title, children, width = 520 }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; width?: number }) {
  const t = useT();
  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div className="fixed inset-0 z-40 bg-black/50" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.aside
            role="dialog"
            aria-modal="true"
            className="fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l border-line bg-panel shadow-2xl"
            style={{ maxWidth: width }}
            initial={{ x: 40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 40, opacity: 0 }}
            transition={{ duration: 0.18 }}
          >
            <div className="flex items-center justify-between border-b border-line px-5 py-4">
              <div className="min-w-0 text-base font-semibold">{title}</div>
              <button className="rounded-md p-1.5 text-muted hover:bg-white/5 hover:text-ink" onClick={onClose} aria-label={t('common.close')}>
                <X size={18} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-5">{children}</div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}

export function Modal({ open, onClose, children, width = 440 }: { open: boolean; onClose: () => void; children: ReactNode; width?: number }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={onClose}>
          <motion.div
            role="dialog"
            aria-modal="true"
            className="card w-full bg-panel"
            style={{ maxWidth: width }}
            initial={{ scale: 0.97, y: 8 }}
            animate={{ scale: 1, y: 0 }}
            exit={{ scale: 0.97, y: 8 }}
            onMouseDown={(e) => e.stopPropagation()}
          >
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Stat({ label, value, sub, color }: { label: string; value: ReactNode; sub?: ReactNode; color?: string }) {
  return (
    <div className="min-w-0">
      <div className="text-[11px] font-medium uppercase tracking-wider text-muted">{label}</div>
      <div className="kpi mt-1 truncate text-lg" style={color ? { color } : undefined}>
        {value}
      </div>
      {sub && <div className="mt-0.5 text-xs text-muted">{sub}</div>}
    </div>
  );
}

export function LevelPill({ level }: { level: string }) {
  const map: Record<string, string> = {
    HIGH: '#FF4B4B',
    FAILED: '#FF4B4B',
    DETECTED: '#FFBD45',
    MODERATE: '#FFBD45',
    DEGRADED: '#FFBD45',
    LOW: '#21C98B',
    NORMAL: '#21C98B',
    'NOT DETECTED': '#21C98B',
  };
  const c = map[level] ?? '#94A7BC';
  return (
    <span className="chip" style={{ color: c, background: `${c}18` }}>
      {level}
    </span>
  );
}

export function RiskBar({ value }: { value: number }) {
  const c = value >= 60 ? '#FF4B4B' : value >= 30 ? '#FFBD45' : '#21C98B';
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/5">
        <div className="h-full rounded-full transition-all duration-500" style={{ width: `${Math.min(100, Math.max(2, value))}%`, background: c }} />
      </div>
      <span className="kpi w-9 text-right text-xs" style={{ color: c }}>
        {value.toFixed(0)}
      </span>
    </div>
  );
}
