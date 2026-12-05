import { AnimatePresence, motion } from 'framer-motion';
import {
  Activity,
  AlertOctagon,
  BarChart3,
  Bell,
  Brain,
  Building2,
  Cpu,
  FileClock,
  Flame,
  LayoutDashboard,
  LifeBuoy,
  LogIn,
  LogOut,
  Menu,
  PencilRuler,
  PlayCircle,
  Settings as SettingsIcon,
  ShieldCheck,
  Users,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { roleAtLeast, useStore } from '../hooks/useStore';
import { LOCALES, useLocale, useT } from '../i18n';
import { api } from '../services/api';
import { fmtSmoke, fmtTemp, fmtTime, SEVERITY_COLOR, statusColor, timeAgo } from '../utils/format';
import { startAlarmLoop, stopAlarmLoop, unlockAudio } from '../utils/sound';
import { Modal, SimTag, StatusBadge } from '../components/ui';
import QuickCallBar from '../components/emergency/QuickCallBar';

const NAV = [
  { section: 'nav.section.monitor', items: [
    { to: '/', key: 'nav.overview', icon: LayoutDashboard },
    { to: '/building', key: 'nav.building', icon: Building2 },
    { to: '/sensors', key: 'nav.sensors', icon: Cpu },
  ] },
  { section: 'nav.section.respond', items: [
    { to: '/emergency', key: 'nav.emergency', icon: AlertOctagon },
    { to: '/incidents', key: 'nav.incidents', icon: FileClock },
    { to: '/my-safety', key: 'nav.mysafety', icon: LifeBuoy },
  ] },
  { section: 'nav.section.insight', items: [
    { to: '/ai', key: 'nav.ai', icon: Brain },
    { to: '/analytics', key: 'nav.analytics', icon: BarChart3 },
  ] },
  { section: 'nav.section.setup', items: [
    { to: '/designer', key: 'nav.designer', icon: PencilRuler },
    { to: '/recipients', key: 'nav.recipients', icon: Users },
    { to: '/settings', key: 'nav.settings', icon: SettingsIcon },
  ] },
];

const STATUS_KEY: Record<string, string> = {
  DRAFT: 'bld.draft',
  NEEDS_REVIEW: 'bld.needsReview',
  CHANGES_PENDING: 'bld.changesPending',
  PROCESSING: 'bld.processing',
  FAILED: 'bld.failed',
  PUBLISHED: 'bld.published',
};

function BuildingSelect() {
  const t = useT();
  const buildings = useStore((s) => s.buildings);
  const buildingId = useStore((s) => s.buildingId);
  const selectBuilding = useStore((s) => s.selectBuilding);
  const summary = useStore((s) => s.summary);
  if (buildings.length <= 1) return <span className="truncate text-sm font-medium">{buildings[0]?.name ?? summary?.building_name ?? 'FireGuard 360'}</span>;
  return (
    <select className="input w-auto max-w-[260px] py-1.5 text-sm font-medium" value={buildingId ?? ''} onChange={(e) => selectBuilding(Number(e.target.value))} aria-label={t('bld.select')} data-testid="building-select">
      {buildings.map((b) => (
        <option key={b.id} value={b.id}>
          {b.name}
          {b.routable ? '' : ` (${t(STATUS_KEY[b.processing_status] ?? 'bld.draft').toLowerCase()})`}
        </option>
      ))}
    </select>
  );
}

export function Logo() {
  const t = useT();
  return (
    <div className="flex items-center gap-2.5">
      <div className="relative grid h-9 w-9 place-items-center rounded-lg bg-gradient-to-br from-cyan/20 to-primary/30 ring-1 ring-primary/40">
        <ShieldCheck size={20} className="text-cyan" />
        <Flame size={11} className="absolute bottom-1.5 right-1.5 text-[#FF8A3D]" />
      </div>
      <div className="leading-tight">
        <div className="text-[15px] font-bold tracking-tight">
          FireGuard <span className="text-cyan">360</span>
        </div>
        <div className="text-[10px] uppercase tracking-[0.14em] text-muted">{t('shell.tagline')}</div>
      </div>
    </div>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const t = useT();
  const summary = useStore((s) => s.summary);
  const openAlerts = summary?.open_incidents ?? 0;
  return (
    <nav className="flex h-full flex-col gap-6 px-3 py-5">
      <div className="px-2">
        <Logo />
      </div>
      <div className="flex-1 space-y-5 overflow-y-auto">
        {NAV.map((g) => (
          <div key={g.section}>
            <div className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted/70">{t(g.section)}</div>
            <ul className="space-y-0.5">
              {g.items.map((it) => (
                <li key={it.to}>
                  <NavLink
                    to={it.to}
                    end={it.to === '/'}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      `group flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${
                        isActive ? 'bg-primary/15 text-ink ring-1 ring-inset ring-primary/40' : 'text-muted hover:bg-white/[0.04] hover:text-ink'
                      }`
                    }
                  >
                    <it.icon size={17} className="shrink-0" />
                    <span className="flex-1 truncate">{t(it.key)}</span>
                    {it.to === '/emergency' && openAlerts > 0 && (
                      <span className="rounded-full bg-crit px-1.5 text-[10px] font-bold text-white">{openAlerts}</span>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <SystemMini />
    </nav>
  );
}

function SystemMini() {
  const t = useT();
  const summary = useStore((s) => s.summary);
  const sim = useStore((s) => s.simulation);
  const st = summary?.system_status ?? 'NORMAL';
  const c = statusColor(st);
  return (
    <div className="rounded-xl border border-line/70 bg-card/80 p-3 text-xs">
      <div className="flex items-center justify-between">
        <span className="text-muted">{t('shell.system')}</span>
        <span className="flex items-center gap-1.5 font-semibold" style={{ color: c }}>
          <span className="h-1.5 w-1.5 rounded-full blink" style={{ background: c }} />
          {t(`status.${st}`)}
        </span>
      </div>
      <div className="mt-2 flex items-center justify-between text-muted">
        <span>Tick #{sim?.tick_no ?? 0}</span>
        <span>{sim?.last_tick_ms ? `${sim.last_tick_ms.toFixed(0)} ms` : '—'}</span>
      </div>
      <div className="mt-2 border-t border-line/60 pt-2 text-[10px] leading-snug text-muted/80">
        {t('shell.disclaimer')}
      </div>
    </div>
  );
}

function ConnBadge() {
  const t = useT();
  const conn = useStore((s) => s.conn);
  const c = conn === 'live' ? '#21C98B' : conn === 'polling' ? '#FFBD45' : conn === 'offline' ? '#FF4B4B' : '#94A7BC';
  return (
    <span className="hidden items-center gap-1.5 rounded-md border border-line px-2 py-1 text-xs text-muted sm:flex" title={t('shell.realtime')}>
      <span className={`h-1.5 w-1.5 rounded-full ${conn === 'live' ? 'blink' : ''}`} style={{ background: c }} />
      {t(`conn.${conn}`)}
    </span>
  );
}

function NotificationsMenu() {
  const t = useT();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { notifications, unread, markAllRead } = useStore();
  const navigate = useNavigate();
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, []);
  return (
    <div className="relative" ref={ref}>
      <button className="relative rounded-lg border border-line p-2 text-muted hover:text-ink" onClick={() => setOpen((o) => !o)} aria-label={t('shell.notifications')} data-testid="notifications-button">
        <Bell size={17} />
        {unread > 0 && (
          <span className="absolute -right-1.5 -top-1.5 min-w-[18px] rounded-full bg-crit px-1 text-center text-[10px] font-bold leading-[18px] text-white">{unread > 99 ? '99+' : unread}</span>
        )}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} className="card absolute right-0 z-50 mt-2 w-[min(380px,calc(100vw-24px))] bg-panel">
            <div className="flex items-center justify-between border-b border-line px-4 py-3">
              <span className="text-sm font-semibold">Notifications</span>
              <button className="text-xs text-primary hover:underline" onClick={() => markAllRead()}>
                Mark all read
              </button>
            </div>
            <ul className="max-h-[420px] overflow-y-auto">
              {notifications.length === 0 && <li className="px-4 py-6 text-center text-sm text-muted">{t('common.none')}</li>}
              {notifications.map((n) => {
                const c = n.category === 'critical' ? '#FF4B4B' : n.category === 'warning' ? '#FFBD45' : n.category === 'sensor' ? '#94A7BC' : n.category === 'ai' ? '#36D5F2' : '#168BFF';
                return (
                  <li key={n.id}>
                    <button
                      className={`flex w-full gap-3 border-b border-line/40 px-4 py-3 text-left hover:bg-white/[0.03] ${n.is_read ? 'opacity-70' : ''}`}
                      onClick={() => {
                        setOpen(false);
                        if (n.incident_id) navigate(`/emergency?incident=${n.incident_id}`);
                      }}
                    >
                      <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: c }} />
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center justify-between gap-2">
                          <span className={`truncate text-sm ${n.severity === 'CRITICAL' ? 'font-semibold text-crit' : 'font-medium'}`}>{n.title}</span>
                          <span className="shrink-0 text-[10px] text-muted">{timeAgo(n.created_at)}</span>
                        </span>
                        <span className="mt-0.5 line-clamp-2 text-xs text-muted">{n.message}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function TopBar({ onMenu }: { onMenu: () => void }) {
  const t = useT();
  const { user, logout, requireAuth, simulation, summary, soundEnabled, toggleSound } = useStore();
  const { locale, setLocale } = useLocale();
  const demoActive = !!simulation?.demo.active;
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const startDemo = () =>
    requireAuth(async () => {
      setBusy(true);
      try {
        await api('/api/simulation/demo', { method: 'POST', json: {} });
        navigate('/');
      } catch (e) {
        alert((e as Error).message);
      } finally {
        setBusy(false);
      }
    });
  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-line/70 bg-base/85 px-4 backdrop-blur md:px-6">
      <button className="rounded-lg p-2 text-muted hover:text-ink lg:hidden" onClick={onMenu} aria-label={t('shell.openNav')}>
        <Menu size={20} />
      </button>
      <div className="hidden min-w-0 items-center gap-3 md:flex">
        <Building2 size={16} className="text-muted" />
        <BuildingSelect />
        <StatusBadge status={summary?.system_status ?? 'NORMAL'} />
      </div>
      <div className="ml-auto flex items-center gap-2">
        {demoActive && (
          <span className="chip bg-[#FF8A3D]/15 text-[#FF8A3D] ring-1 ring-inset ring-[#FF8A3D]/40" data-testid="demo-label">
            <PlayCircle size={12} /> {t('top.demoMode')}
          </span>
        )}
        <span className="hidden xl:inline-flex">
          <SimTag />
        </span>
        <ConnBadge />
        <button className="btn bg-gradient-to-r from-[#FF6B3D] to-crit px-3 text-xs font-bold tracking-wide text-white shadow-[0_0_18px_rgba(255,75,75,0.25)] hover:brightness-110" onClick={startDemo} disabled={busy} data-testid="start-demo">
          <PlayCircle size={15} /> <span className="hidden sm:inline">{t('top.demo')}</span>
        </button>
        <select className="input w-auto py-1.5 text-xs" value={locale} onChange={(e) => setLocale(e.target.value)} aria-label={t('set.language')}>
          {LOCALES.map((l) => (
            <option key={l.code} value={l.code}>
              {l.code.toUpperCase()}
            </option>
          ))}
        </select>
        <button
          className={`rounded-lg border border-line p-2 transition ${soundEnabled ? 'text-cyan hover:text-ink' : 'text-muted/60 hover:text-ink'}`}
          onClick={toggleSound}
          title={soundEnabled ? 'Звук тревоги включён (нажмите, чтобы выключить)' : 'Звук тревоги выключен (нажмите, чтобы включить)'}
          aria-label={soundEnabled ? 'Mute alert sound' : 'Unmute alert sound'}
          data-testid="sound-toggle"
        >
          {soundEnabled ? <Volume2 size={17} /> : <VolumeX size={17} />}
        </button>
        <NotificationsMenu />
        {user ? (
          <div className="flex items-center gap-2 border-l border-line pl-3">
            <div className="grid h-8 w-8 place-items-center rounded-full bg-primary/20 text-xs font-bold text-primary">{user.username.slice(0, 2).toUpperCase()}</div>
            <div className="hidden leading-tight sm:block">
              <div className="text-xs font-medium">{user.full_name || user.username}</div>
              <div className="text-[10px] uppercase tracking-wider text-muted">{user.role}</div>
            </div>
            <button className="rounded-md p-1.5 text-muted hover:text-ink" onClick={logout} title={t('top.signOut')} aria-label={t('top.signOut')}>
              <LogOut size={16} />
            </button>
          </div>
        ) : (
          <button className="btn-ghost py-1.5 text-xs" onClick={() => requireAuth(() => undefined)}>
            <LogIn size={15} /> {t('top.signIn')}
          </button>
        )}
      </div>
    </header>
  );
}

function LoginModal() {
  const t = useT();
  const { loginOpen, closeLogin, login } = useStore();
  const [u, setU] = useState('');
  const [p, setP] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await login(u, p);
      setP('');
    } catch (e2) {
      setErr((e2 as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open={loginOpen} onClose={closeLogin}>
      <form onSubmit={submit} className="p-6">
        <div className="mb-5">
          <Logo />
        </div>
        <h2 className="text-lg font-semibold">{t('login.title')}</h2>
        <p className="mt-1 text-sm text-muted">{t('login.desc')}</p>
        <div className="mt-5 space-y-3">
          <div>
            <label className="label" htmlFor="lg-u">{t('login.username')}</label>
            <input id="lg-u" className="input" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} autoFocus />
          </div>
          <div>
            <label className="label" htmlFor="lg-p">{t('login.password')}</label>
            <input id="lg-p" type="password" className="input" autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} />
          </div>
          {err && <div className="rounded-md bg-crit/10 px-3 py-2 text-sm text-crit">{err}</div>}
        </div>
        <div className="mt-5 flex items-center justify-between gap-3">
          <span className="text-xs text-muted">{t('login.hint')}</span>
          <button className="btn-primary" disabled={busy || !u || !p}>{t('login.submit')}</button>
        </div>
      </form>
    </Modal>
  );
}

function EmergencyOverlay() {
  const t = useT();
  const { emergency, dismissEmergency, requireAuth, user, soundEnabled } = useStore();
  const navigate = useNavigate();
  useEffect(() => {
    if (emergency && soundEnabled) startAlarmLoop();
    else stopAlarmLoop();
    return () => stopAlarmLoop();
  }, [emergency?.id, soundEnabled]);
  if (!emergency) return null;
  const i = emergency;
  const ack = () =>
    requireAuth(async () => {
      try {
        await api(`/api/incidents/${i.id}/acknowledge`, { method: 'POST' });
      } catch {
        /* already acknowledged */
      }
      dismissEmergency();
    });
  return (
    <>
      <div className="fixed inset-x-0 top-0 z-[55] flex justify-center p-3">
        <div className="w-full max-w-3xl overflow-hidden rounded-xl border border-crit/60 bg-[#2A0F16]/95 shadow-glowc backdrop-blur" role="alertdialog" aria-live="assertive" data-testid="emergency-overlay">
          <div className="flex items-center gap-2 bg-crit px-4 py-2 text-sm font-bold tracking-wider text-white">
            <AlertOctagon size={18} className="blink" /> {t('emg.overlayTitle')} · {i.code}
            <span className="ml-auto flex items-center gap-2 text-xs font-medium opacity-90">
              {i.is_simulated && 'SIMULATED'} · {fmtTime(i.timestamp)}
              <button onClick={dismissEmergency} aria-label={t('common.close')} className="rounded p-0.5 hover:bg-white/20">
                <X size={16} />
              </button>
            </span>
          </div>
          <div className="grid gap-4 p-4 md:grid-cols-[1.1fr_1fr]">
            <div>
              <div className="text-lg font-semibold">{i.room_name}</div>
              <div className="text-sm text-muted">
                {i.building_name} · {t('common.floor')} {i.floor_number}
              </div>
              <div className="mt-3 grid grid-cols-3 gap-2 text-center">
                <Mini label={t('room.temperature')} value={fmtTemp(i.temperature)} />
                <Mini label={t('room.smoke')} value={fmtSmoke(i.smoke)} />
                <Mini label={t('room.risk')} value={i.risk_score != null ? i.risk_score.toFixed(0) : '—'} />
              </div>
              <div className="mt-2 flex flex-wrap gap-2 text-xs">
                <span className="text-muted">AI:</span> <StatusBadge status={i.ai_prediction} />
                <span className="text-muted">Rules:</span> <StatusBadge status={i.rule_result} />
              </div>
            </div>
            <div className="text-sm">
              <p className="line-clamp-4 text-ink/90">{i.explanation}</p>
              <p className="mt-2 text-xs text-warn">{t('emg.noAuto')}</p>
              <div className="mt-3 flex gap-2">
                <button className="btn-danger" onClick={() => { dismissEmergency(); navigate(`/emergency?incident=${i.id}`); }}>
                  {t('emg.view')}
                </button>
                {(!user || roleAtLeast(user, 'OPERATOR')) && (
                  <button className="btn-ghost" onClick={ack}>
                    {t('emg.ack')}
                  </button>
                )}
              </div>
            </div>
          </div>
          <div className="px-4 pb-4">
            <QuickCallBar incident={i} compact />
          </div>
        </div>
      </div>
    </>
  );
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md bg-black/25 px-2 py-1.5">
      <div className="truncate text-[10px] uppercase tracking-wider text-muted">{label}</div>
      <div className="kpi text-sm text-crit">{value}</div>
    </div>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const emergencyActive = useStore((s) => s.summary?.system_status === 'EMERGENCY');
  useEffect(() => {
    const unlock = () => unlockAudio();
    window.addEventListener('pointerdown', unlock, { once: true });
    window.addEventListener('keydown', unlock, { once: true });
    return () => {
      window.removeEventListener('pointerdown', unlock);
      window.removeEventListener('keydown', unlock);
    };
  }, []);
  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-line/70 bg-panel/70 lg:block">
        <Sidebar />
      </aside>
      <AnimatePresence>
        {mobileOpen && (
          <>
            <motion.div className="fixed inset-0 z-40 bg-black/60 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setMobileOpen(false)} />
            <motion.aside className="fixed inset-y-0 left-0 z-50 w-64 border-r border-line bg-panel lg:hidden" initial={{ x: -260 }} animate={{ x: 0 }} exit={{ x: -260 }}>
              <Sidebar onNavigate={() => setMobileOpen(false)} />
            </motion.aside>
          </>
        )}
      </AnimatePresence>
      <div className="flex min-w-0 flex-1 flex-col">
        {emergencyActive && <div className="h-1 w-full bg-crit pulse-critical" />}
        <TopBar onMenu={() => setMobileOpen(true)} />
        <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-5 md:px-6">{children}</main>
      </div>
      <LoginModal />
      <EmergencyOverlay />
    </div>
  );
}

export function ActivityFeed({ limit = 14, compact = false }: { limit?: number; compact?: boolean }) {
  const events = useStore((s) => s.events);
  const t = useT();
  if (!events.length) return <div className="py-6 text-center text-sm text-muted">{t('common.none')}</div>;
  return (
    <ul className="space-y-1" data-testid="activity-feed">
      {events.slice(0, limit).map((e) => {
        const c = SEVERITY_COLOR[e.severity] ?? '#94A7BC';
        return (
          <li key={e.id} className="flex gap-3 rounded-md px-2 py-2 hover:bg-white/[0.02]">
            <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-md" style={{ background: `${c}1a`, color: c }}>
              <Activity size={13} />
            </span>
            <div className="min-w-0 flex-1">
              <div className={`text-[13px] leading-snug ${compact ? 'line-clamp-2' : ''}`}>{e.message}</div>
              <div className="mt-0.5 text-[11px] text-muted">
                {fmtTime(e.timestamp)}
                {e.room_name ? ` · ${e.room_name}` : ''}
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
