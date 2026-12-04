import { BellRing, CheckCircle2, ChevronDown, ChevronRight, Megaphone, PhoneOff, Route, ShieldCheck, Users } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Card, Modal, SimTag } from '../ui';
import { useBuilding, useFetch } from '../../hooks/useData';
import { roleAtLeast, useStore } from '../../hooks/useStore';
import { useT, type TFn } from '../../i18n';
import { api, ApiError } from '../../services/api';
import type { AlertPreview, EmergencyNotificationItem, EmergencyStatus } from '../../types/advanced';
import { fmtTime } from '../../utils/format';

const STATUS_COLOR: Record<string, string> = { NORMAL: '#21C98B', WARNING: '#FFBD45', UNVERIFIED_ALERT: '#FF8A3D', VERIFIED_EMERGENCY: '#FF4B4B' };
const GROUPS = ['EMPLOYEE', 'ADMINISTRATION', 'SECURITY', 'VISITOR', 'COORDINATOR'];
const CHANNELS = ['sms', 'push', 'email', 'in_app'];
const DELIVERY_COLOR: Record<string, string> = { DELIVERED: '#21C98B', SENT: '#36D5F2', QUEUED: '#94A7BC', FAILED: '#FF4B4B', SKIPPED: '#7C8BA1' };

// Known refusals from the notification safety rules -> translated text (the server message stays English).
const KNOWN_ERRORS: [string, string][] = [
  ['All Clear can only be sent after', 'emc.err.notResolved'],
  ['All Clear must reference', 'emc.err.needIncident'],
  ['Staff alerts are only sent', 'emc.err.staffVerified'],
  ['The incident belongs to another building', 'emc.err.otherBuilding'],
];
const errMsg = (e: unknown, t?: TFn) => {
  let m: string;
  if (!(e instanceof ApiError)) m = String(e);
  else {
    try {
      const d = JSON.parse(e.message);
      m = d.message ?? d.detail ?? e.message;
    } catch {
      m = e.message;
    }
  }
  const hit = t && KNOWN_ERRORS.find(([prefix]) => m.includes(prefix));
  return hit && t ? t(hit[1]) : m;
};

/** Emergency communication + verified-emergency status for the selected building (Emergency Center). */
export default function EmergencyComms() {
  const t = useT();
  const bid = useStore((s) => s.buildingId);
  const user = useStore((s) => s.user);
  const requireAuth = useStore((s) => s.requireAuth);
  const incV = useStore((s) => s.incidentsVersion);
  const adv = useStore((s) => s.advVersion);
  const { data: st, reload } = useFetch<EmergencyStatus>(bid ? `/api/buildings/${bid}/emergency/status` : null, [incV, adv], { every: 4000 });
  const [activateOpen, setActivateOpen] = useState(false);
  const [clearOpen, setClearOpen] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [openN, setOpenN] = useState<number | null>(null);
  const isAdmin = roleAtLeast(user, 'ADMIN');
  const canOperate = !user || roleAtLeast(user, 'OPERATOR');

  if (!st || !Array.isArray(st.incidents)) return null;
  const color = STATUS_COLOR[st.emergency_status];
  const critical = st.incidents.filter((i) => i.severity === 'CRITICAL');
  const unverified = critical.filter((i) => !i.verified);

  const verify = (id: number) =>
    requireAuth(async () => {
      try {
        await api(`/api/incidents/${id}/verify`, { method: 'POST' });
        setMsg({ ok: true, text: t('emc.verifiedMsg') });
        reload();
      } catch (e) {
        setMsg({ ok: false, text: errMsg(e, t) });
      }
    });

  return (
    <div className="space-y-5" data-testid="emergency-comms">
      {/* status banner */}
      <div className="overflow-hidden rounded-xl border" style={{ borderColor: `${color}80`, background: `${color}10` }}>
        <div className="flex flex-wrap items-center gap-3 px-4 py-3">
          <span className={`h-3 w-3 rounded-full ${st.emergency_status === 'VERIFIED_EMERGENCY' ? 'blink' : ''}`} style={{ background: color }} />
          <div className="min-w-0">
            <div className="text-base font-bold tracking-wide" style={{ color }} data-testid="emergency-status">
              {t(`emc.status.${st.emergency_status}`)}
            </div>
            <div className="text-xs text-muted">
              {st.building.name}
              {st.affected_floors.length > 0 && ` · ${t('emc.floorsList', { list: st.affected_floors.join(', ') })}`}
              {st.affected_rooms.length > 0 && ` · ${st.affected_rooms.map((r) => r.name).slice(0, 4).join(', ')}`}
            </div>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {canOperate &&
              unverified.slice(0, 2).map((i) => (
                <button key={i.id} className="btn-warn text-xs" onClick={() => verify(i.id)} data-testid={`verify-${i.id}`}>
                  <ShieldCheck size={14} /> {t('emc.verify')} · {i.code}
                </button>
              ))}
            <button
              className="btn bg-gradient-to-r from-[#FF6B3D] to-crit px-4 text-xs font-bold tracking-wider text-white shadow-[0_0_18px_rgba(255,75,75,0.3)] hover:brightness-110"
              onClick={() => requireAuth(() => setActivateOpen(true))}
              data-testid="activate-alert"
            >
              <Megaphone size={15} /> {t('emc.activate')}
            </button>
            <button className="btn-ghost text-xs" onClick={() => requireAuth(() => setClearOpen(true))} data-testid="all-clear">
              <CheckCircle2 size={14} /> {t('emc.allClear')}
            </button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t px-4 py-2 text-[11px] text-muted" style={{ borderColor: `${color}30` }}>
          <span className="flex items-center gap-1.5"><PhoneOff size={12} /> {t('emc.noEmergencyServices')}</span>
          <span>{t('emc.verification')}</span>
        </div>
      </div>
      {msg && <div className={`rounded-md px-3 py-2 text-sm ${msg.ok ? 'bg-ok/10 text-ok' : 'bg-crit/10 text-crit'}`}>{msg.text}</div>}

      <div className="grid gap-5 lg:grid-cols-3">
        <Card title={<span className="flex items-center gap-2"><Route size={14} /> {t('emc.evacuation')}</span>}>
          {!st.evacuation ? (
            <p className="text-sm text-warn">{t('twin.notRoutable')}</p>
          ) : (
            <div className="space-y-2 text-sm">
              <div className="grid grid-cols-3 gap-2 text-center">
                <Mini label={t('emc.blocked')} value={st.evacuation.blocked_edges} color="#FF4B4B" />
                <Mini label={t('emc.caution')} value={st.evacuation.caution_edges} color="#FFBD45" />
                <Mini label={t('emc.exits')} value={st.evacuation.exits.length} color="#21C98B" />
              </div>
              {st.evacuation.danger_rooms.map((d) => <div key={d.room_id} className="text-xs text-crit">⛔ {d.name}: {d.reason}</div>)}
              {st.evacuation.caution_rooms.map((d) => <div key={d.room_id} className="text-xs text-warn">⚠ {d.name}: {d.reason}</div>)}
              <Link to="/building" className="inline-block text-xs text-primary hover:underline" onClick={() => localStorage.setItem('fg360.twin', '2d')}>
                {t('emc.open2d')}
              </Link>
            </div>
          )}
        </Card>
        <Card title={<span className="flex items-center gap-2"><Users size={14} /> {t('emc.recipients')}</span>}>
          <div className="grid grid-cols-2 gap-2 text-center">
            <Mini label={t('emc.registered')} value={st.recipients.total} />
            <Mini label={t('emc.consented')} value={st.recipients.consent_granted} color="#21C98B" />
          </div>
          <div className="mt-3 space-y-1 text-xs text-muted">
            <div>
              SMS: <b className={st.providers.sms.live ? 'text-ok' : 'text-cyan'}>{st.providers.sms.live ? t('emc.smsLive', { provider: st.providers.sms.provider ?? '' }) : t('emc.simMode')}</b> — {st.providers.sms.live ? st.providers.sms.note : t('emc.smsSimNote')}
            </div>
            <div>{t('emc.providersLine', { push: st.providers.push, email: st.providers.email_live ? 'SMTP' : t('emc.simMode') })}</div>
          </div>
          {isAdmin && <Link to="/recipients" className="mt-2 inline-block text-xs text-primary hover:underline">{t('emc.manage')}</Link>}
        </Card>
        <Card title={t('emc.policy')}>
          <ul className="space-y-1.5 text-xs">
            <li>{st.policy.auto_staff_alert ? '✓' : '✕'} {t('emc.pol.staff', { groups: st.policy.staff_groups.join(', ') })}</li>
            <li>{st.policy.anomaly_staff_notice ? '✓' : '✕'} {t('emc.pol.anomaly')}</li>
            <li className={st.policy.auto_evacuation_enabled ? 'text-warn' : 'text-muted'}>
              {st.policy.auto_evacuation_enabled ? `✓ ${t('emc.pol.autoOn', { ref: st.policy.procedure_reference })}` : `✕ ${t('emc.pol.autoOff')}`}
            </li>
            <li className="text-muted">{t('emc.pol.rate', { n: st.policy.rate_limit_per_recipient, min: st.policy.rate_limit_window_minutes })}</li>
          </ul>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Card title={<span className="flex items-center gap-2"><BellRing size={14} /> {t('emc.notifications')}</span>} bodyClass="max-h-[520px] overflow-y-auto p-3">
          {st.notifications.length === 0 ? (
            <div className="py-6 text-center text-sm text-muted">{t('emc.noNotifications')}</div>
          ) : (
            <ul className="space-y-2" data-testid="emergency-notifications">
              {st.notifications.map((n) => (
                <NotificationRow key={n.id} n={n} open={openN === n.id} onToggle={() => setOpenN(openN === n.id ? null : n.id)} canSeeDetail={!!user && roleAtLeast(user, 'OPERATOR')} />
              ))}
            </ul>
          )}
        </Card>
        <Card title={t('emc.timeline')} bodyClass="max-h-[520px] overflow-y-auto p-4">
          {st.timeline.length === 0 ? (
            <div className="py-6 text-center text-sm text-muted">—</div>
          ) : (
            <ul className="space-y-1.5 border-l border-line pl-3 text-xs" data-testid="emergency-timeline">
              {st.timeline.map((e) => (
                <li key={e.id} className={e.severity === 'CRITICAL' ? 'text-crit' : e.severity === 'WARNING' ? 'text-warn' : ''}>
                  <span className="font-mono text-muted">{fmtTime(e.timestamp)}</span> — {e.message}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {bid && activateOpen && <ActivateModal bid={bid} st={st} onClose={() => setActivateOpen(false)} onSent={(text) => { setActivateOpen(false); setMsg({ ok: true, text }); reload(); }} />}
      {bid && clearOpen && <AllClearModal bid={bid} st={st} onClose={() => setClearOpen(false)} onSent={(text) => { setClearOpen(false); setMsg({ ok: true, text }); reload(); }} />}
    </div>
  );
}

function Mini({ label, value, color }: { label: string; value: number | string; color?: string }) {
  return (
    <div className="rounded-md bg-white/[0.03] px-2 py-2">
      <div className="kpi text-lg" style={color ? { color } : undefined}>{value}</div>
      <div className="text-[10px] uppercase tracking-wider text-muted">{label}</div>
    </div>
  );
}

function NotificationRow({ n, open, onToggle, canSeeDetail }: { n: EmergencyNotificationItem; open: boolean; onToggle: () => void; canSeeDetail: boolean }) {
  const t = useT();
  const { data } = useFetch<EmergencyNotificationItem & { deliveries: { id: number; recipient: string; group: string | null; to: string | null; channel: string; status: string; error: string | null; is_simulated: boolean; ack_status: string | null }[] }>(open && canSeeDetail ? `/api/emergency/notifications/${n.id}` : null, [open], { every: open ? 3000 : undefined });
  const s = n.stats;
  const lvl = n.level === 'EVACUATION_COMMAND' ? '#FF4B4B' : n.level === 'ALL_CLEAR' ? '#21C98B' : n.level === 'VERIFIED_EMERGENCY' ? '#FF8A3D' : '#FFBD45';
  return (
    <li className="rounded-lg border border-line/70 bg-panel/50">
      <button className="flex w-full items-start gap-2 px-3 py-2.5 text-left" onClick={onToggle}>
        {open ? <ChevronDown size={15} className="mt-0.5 text-muted" /> : <ChevronRight size={15} className="mt-0.5 text-muted" />}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="chip" style={{ color: lvl, background: `${lvl}18` }}>{n.message_type.replace(/_/g, ' ')}</span>
            <span className="chip bg-white/5">{n.mode}</span>
            <span className="chip bg-white/5">{n.status}</span>
            {n.is_simulated && <SimTag />}
            <span className="ml-auto text-muted">{fmtTime(n.created_at)}</span>
          </div>
          <div className="mt-1 text-xs text-muted">
            {t('emc.rowMeta', { id: n.id, incident: n.incident_code ?? t('emc.noIncident'), by: n.created_by, count: n.recipient_count, channels: n.channels.join(', ') })}
            {n.target_zones.floors?.length ? ` · ${t('emc.floorsList', { list: n.target_zones.floors.join(',') })}` : ''}
          </div>
          {s && (
            <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px]">
              {Object.entries(s.by_status).map(([k, v]) => <span key={k} style={{ color: DELIVERY_COLOR[k] ?? '#94A7BC' }}>{k} {v}</span>)}
              {Object.keys(s.acknowledgements).length > 0 && (
                <span className="text-muted">
                  · {t('emc.acks')}: {Object.entries(s.acknowledgements).map(([k, v]) => `${k} ${v}`).join(', ')}
                </span>
              )}
            </div>
          )}
          {n.is_simulated && <div className="mt-1 text-[10px] text-cyan">{t('emc.simulated')}</div>}
        </div>
      </button>
      {open && (
        <div className="border-t border-line/60 px-3 py-2">
          {!canSeeDetail ? (
            <div className="text-xs text-muted">{t('emc.signInDetail')}</div>
          ) : !data ? (
            <div className="text-xs text-muted">…</div>
          ) : (
            <div className="max-h-64 overflow-y-auto">
              <table className="w-full text-[11px]">
                <thead className="text-left text-muted">
                  <tr><th className="py-1">{t('emc.col.recipient')}</th><th>{t('emc.col.channel')}</th><th>{t('emc.col.to')}</th><th>{t('emc.col.status')}</th><th>{t('emc.col.ack')}</th></tr>
                </thead>
                <tbody>
                  {data.deliveries.map((d) => (
                    <tr key={d.id} className="border-t border-line/40">
                      <td className="py-1">{d.recipient} <span className="text-muted">{d.group}</span></td>
                      <td>{d.channel}{d.is_simulated && <span className="text-cyan"> ({t('emc.sim')})</span>}</td>
                      <td className="font-mono">{d.to ?? '—'}</td>
                      <td style={{ color: DELIVERY_COLOR[d.status] }} title={d.error ?? ''}>{d.status}{d.error ? ' ⓘ' : ''}</td>
                      <td className={d.ack_status === 'NEED_HELP' ? 'font-semibold text-crit' : d.ack_status === 'SAFE' ? 'text-ok' : 'text-muted'}>{d.ack_status ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </li>
  );
}

function ActivateModal({ bid, st, onClose, onSent }: { bid: number; st: EmergencyStatus; onClose: () => void; onSent: (t: string) => void }) {
  const t = useT();
  const user = useStore((s) => s.user);
  const { building } = useBuilding();
  const floors = building?.floors.map((f) => f.floor_number).sort((a, b) => a - b) ?? [];
  const crit = st.incidents.filter((i) => i.severity === 'CRITICAL');
  const [form, setForm] = useState({
    message_type: 'fire_emergency',
    incident_id: (crit.find((i) => i.verified) ?? crit[0])?.id ?? null as number | null,
    floors: [] as number[],
    groups: [] as string[],
    channels: ['sms', 'push', 'in_app'],
    language: 'auto',
  });
  const [preview, setPreview] = useState<AlertPreview | null>(null);
  const [word, setWord] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isAdmin = roleAtLeast(user, 'ADMIN');
  const set = (k: string, v: unknown) => {
    setForm((f) => ({ ...f, [k]: v }));
    setPreview(null);
  };
  const body = () => ({ ...form, floors: form.floors.length ? form.floors : null, groups: form.groups.length ? form.groups : null });

  useEffect(() => {
    let alive = true;
    setErr(null);
    api<AlertPreview>(`/api/buildings/${bid}/emergency/preview`, { method: 'POST', json: body() })
      .then((p) => alive && setPreview(p))
      .catch((e) => alive && setErr(errMsg(e, t)));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bid, form]);

  const toggle = (k: 'floors' | 'groups' | 'channels', v: any) => set(k, (form[k] as any[]).includes(v) ? (form[k] as any[]).filter((x) => x !== v) : [...form[k], v]);

  return (
    <Modal open onClose={onClose} width={860}>
      <div className="flex max-h-[90vh] flex-col">
        <div className="flex items-center gap-2 bg-crit px-5 py-3 text-sm font-bold tracking-wider text-white">
          <Megaphone size={18} /> {t('emc.activate')}
        </div>
        <div className="grid flex-1 gap-5 overflow-y-auto p-5 md:grid-cols-[300px_minmax(0,1fr)]">
          <div className="space-y-3 text-sm">
            <div>
              <label className="label">{t('emc.messageType')}</label>
              <select className="input" value={form.message_type} onChange={(e) => set('message_type', e.target.value)}>
                {['fire_emergency', 'evacuation', 'smoke_warning', 'zone_closure', 'staff_alert'].map((m) => (
                  <option key={m} value={m}>{t(`emc.mt.${m}`)}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">{t('emc.incident')}</label>
              <select className="input" value={form.incident_id ?? ''} onChange={(e) => set('incident_id', e.target.value ? Number(e.target.value) : null)}>
                <option value="">{t('emc.noneManual')}</option>
                {st.incidents.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.code} · {i.severity} · {i.room_name} {i.verified ? t('emc.verifiedMark') : t('emc.unverifiedMark')}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">{t('emc.floors')} {t('emc.floorsHint')}</label>
              <div className="flex flex-wrap gap-2">
                {floors.map((f) => (
                  <label key={f} className="flex items-center gap-1 text-xs"><input type="checkbox" checked={form.floors.includes(f)} onChange={() => toggle('floors', f)} /> F{f}</label>
                ))}
              </div>
            </div>
            <div>
              <label className="label">{t('emc.groups')} {t('emc.groupsHint')}</label>
              <div className="flex flex-wrap gap-2">
                {GROUPS.map((g) => (
                  <label key={g} className="flex items-center gap-1 text-xs"><input type="checkbox" checked={form.groups.includes(g)} onChange={() => toggle('groups', g)} /> {g}</label>
                ))}
              </div>
            </div>
            <div>
              <label className="label">{t('emc.channels')}</label>
              <div className="flex flex-wrap gap-2">
                {CHANNELS.map((c) => (
                  <label key={c} className="flex items-center gap-1 text-xs"><input type="checkbox" checked={form.channels.includes(c)} onChange={() => toggle('channels', c)} /> {c}</label>
                ))}
              </div>
            </div>
            <div>
              <label className="label">{t('emc.language')}</label>
              <select className="input" value={form.language} onChange={(e) => set('language', e.target.value)}>
                <option value="auto">{t('emc.auto')}</option>
                <option value="kk">Қазақша</option>
                <option value="ru">Русский</option>
                <option value="en">English</option>
              </select>
            </div>
          </div>

          <div className="min-w-0 space-y-3 text-sm" data-testid="alert-preview">
            <div className="text-xs font-semibold uppercase tracking-wider text-muted">{t('emc.preview')}</div>
            {err && <div className="rounded-md bg-crit/10 px-3 py-2 text-crit">{err}</div>}
            {!preview && !err && <div className="text-muted">…</div>}
            {preview && (
              <>
                {preview.simulation.any_simulated && (
                  <div className="rounded-md border border-cyan/40 bg-cyan/10 px-3 py-2 text-xs text-cyan">
                    {t('emc.simBanner', { n: preview.simulation.simulated_recipients, provider: preview.simulation.sms_provider.live ? preview.simulation.sms_provider.provider ?? '' : t('emc.simulatedWord'), note: preview.simulation.sms_provider.live ? preview.simulation.sms_provider.note : t('emc.smsSimNote') })}
                  </div>
                )}
                {preview.duplicate_of && <div className="rounded-md bg-warn/10 px-3 py-2 text-xs text-warn">{t('emc.duplicate', { id: preview.duplicate_of })}</div>}
                {preview.incident && !preview.incident.verified && <div className="rounded-md bg-warn/10 px-3 py-2 text-xs text-warn">{t('emc.unverifiedWarn', { code: preview.incident.code })}</div>}
                <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  <KV k={t('emc.building')} v={preview.building.name} />
                  <KV k={t('emc.incident')} v={preview.incident ? `${preview.incident.code} · ${preview.incident.room} F${preview.incident.floor_number}` : '—'} />
                  <KV k={t('emc.floors')} v={preview.floors.length ? preview.floors.join(', ') : t('emc.all')} />
                  <KV k={t('emc.groups')} v={preview.groups === 'all' ? t('emc.all') : preview.groups.join(', ')} />
                </div>
                <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                  <span className="kpi text-2xl text-crit" data-testid="estimated-recipients">{preview.estimated_recipients}</span>
                  <span className="text-xs text-muted">{t('emc.recipients')}</span>
                  <span className="text-xs text-muted">{Object.entries(preview.by_channel).map(([k, v]) => `${k}: ${v}`).join(' · ')}</span>
                </div>
                {preview.estimated_recipients === 0 && st.recipients.total === 0 && (
                  <div className="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn" data-testid="no-recipients-hint">
                    {t('emc.noRecipients')}{' '}
                    <Link to="/recipients" className="font-semibold underline">{t('emc.openRecipients')}</Link>
                  </div>
                )}
                <div className="text-xs text-muted">
                  {t('emc.byLocation')}: {Object.entries(preview.by_location).map(([k, v]) => `${t(`geo.${k}`)} ${v}`).join(' · ') || '—'}
                </div>
                {Object.keys(preview.excluded).length > 0 && (
                  <div className="text-xs text-muted">
                    {t('emc.excluded')}: {Object.entries(preview.excluded).map(([k, v]) => {
                      const key = `emc.ex.${k.replace(/[^a-z]+/gi, '_').replace(/^_|_$/g, '')}`;
                      const label = t(key);
                      return `${label === key ? k.replace(/_/g, ' ') : label} ${v}`;
                    }).join(' · ')}
                  </div>
                )}
                {Object.entries(preview.sms_preview).map(([lang, p]) => (
                  <div key={lang} className="rounded-md bg-panel px-3 py-2">
                    <div className="mb-1 flex justify-between text-[10px] uppercase tracking-wider text-muted">
                      <span>SMS · {lang}</span>
                      <span>{t('emc.chars', { n: p.text.length, s: p.segments })}</span>
                    </div>
                    <div className="whitespace-pre-line text-xs">{p.text}</div>
                  </div>
                ))}
                {Object.entries(preview.push_preview).slice(0, 1).map(([lang, p]) => (
                  <div key={lang} className="rounded-md bg-panel px-3 py-2 text-xs">
                    <div className="mb-1 text-[10px] uppercase tracking-wider text-muted">Push · {lang}</div>
                    <b>{p.title}</b> — {p.body}
                  </div>
                ))}
                {preview.near_warning_preview && <div className="text-[11px] text-muted">{t('emc.nearNote')}</div>}
              </>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 border-t border-line px-5 py-3">
          {!isAdmin ? (
            <span className="text-sm text-warn">{t('emc.adminOnly')}</span>
          ) : (
            <>
              <input className="input w-48 font-mono tracking-widest" placeholder="EVACUATE" value={word} onChange={(e) => setWord(e.target.value)} aria-label={t('emc.confirmType')} data-testid="evacuate-word" />
              <span className="text-xs text-muted">{t('emc.confirmType')}</span>
            </>
          )}
          <div className="ml-auto flex gap-2">
            <button className="btn-ghost" onClick={onClose}>{t('common.cancel')}</button>
            {isAdmin && (
              <button
                className="btn-danger"
                disabled={busy || !preview || word.trim().toUpperCase() !== 'EVACUATE' || preview.estimated_recipients === 0}
                data-testid="send-alert"
                onClick={async () => {
                  setBusy(true);
                  setErr(null);
                  try {
                    const r = await api<EmergencyNotificationItem>(`/api/buildings/${bid}/emergency/activate`, { method: 'POST', json: { ...body(), confirm: true, confirmation_text: word } });
                    onSent(t(r.is_simulated ? 'emc.queuedSim' : 'emc.queued', { id: r.id, n: r.recipient_count }));
                  } catch (e) {
                    setErr(errMsg(e, t));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                {t('emc.send')}
              </button>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}

function AllClearModal({ bid, st, onClose, onSent }: { bid: number; st: EmergencyStatus; onClose: () => void; onSent: (t: string) => void }) {
  const t = useT();
  const user = useStore((s) => s.user);
  const isAdmin = roleAtLeast(user, 'ADMIN');
  const sentFor = Array.from(new Map(st.notifications.filter((n) => n.incident_id && n.level !== 'ALL_CLEAR').map((n) => [n.incident_id!, n.incident_code ?? `#${n.incident_id}`])).entries());
  const [type, setType] = useState<'all_clear' | 'cancellation'>('all_clear');
  const [incident, setIncident] = useState<number | null>(sentFor[0]?.[0] ?? null);
  const [confirm, setConfirm] = useState(false);
  const [preview, setPreview] = useState<AlertPreview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const body = { message_type: type, incident_id: incident, channels: ['sms', 'push', 'in_app'], language: 'auto' };
  useEffect(() => {
    setErr(null);
    setPreview(null);
    api<AlertPreview>(`/api/buildings/${bid}/emergency/preview`, { method: 'POST', json: body }).then(setPreview, (e) => setErr(errMsg(e, t)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [type, incident]);
  return (
    <Modal open onClose={onClose} width={560}>
      <div className="space-y-3 p-5 text-sm">
        <div className="flex items-center gap-2 text-base font-semibold text-ok">
          <CheckCircle2 size={18} /> {type === 'all_clear' ? t('emc.allClear') : t('emc.cancel')}
        </div>
        <p className="text-xs text-muted">{t('emc.allClearNeedsResolved')}</p>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label">{t('emc.messageType')}</label>
            <select className="input" value={type} onChange={(e) => setType(e.target.value as 'all_clear' | 'cancellation')}>
              <option value="all_clear">{t('emc.mt.all_clear')}</option>
              <option value="cancellation">{t('emc.mt.cancellation')}</option>
            </select>
          </div>
          <div>
            <label className="label">{t('emc.incident')}</label>
            <select className="input" value={incident ?? ''} onChange={(e) => setIncident(e.target.value ? Number(e.target.value) : null)}>
              <option value="">{t('emc.none')}</option>
              {sentFor.map(([id, code]) => <option key={id} value={id}>{code}</option>)}
            </select>
          </div>
        </div>
        {err && <div className="rounded-md bg-crit/10 px-3 py-2 text-crit">{err}</div>}
        {preview && (
          <div className="rounded-md bg-panel px-3 py-2 text-xs">
            <div className="mb-1 text-muted">{t('emc.recipientsN', { n: preview.estimated_recipients })}</div>
            {Object.entries(preview.sms_preview).slice(0, 2).map(([l, p]) => <div key={l} className="mt-1"><b className="uppercase">{l}:</b> {p.text}</div>)}
          </div>
        )}
        {isAdmin ? (
          <label className="flex items-start gap-2 text-xs">
            <input type="checkbox" className="mt-0.5" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
            {t('emc.clearConfirm')}
          </label>
        ) : (
          <div className="text-xs text-warn">{t('emc.clearAdminOnly')}</div>
        )}
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>{t('common.cancel')}</button>
          {isAdmin && (
            <button
              className="btn-primary"
              disabled={!confirm || !preview}
              onClick={() =>
                api<EmergencyNotificationItem>(`/api/buildings/${bid}/emergency/all-clear`, { method: 'POST', json: { ...body, confirm: true } }).then(
                  (r) => onSent(t(r.is_simulated ? 'emc.clearQueuedSim' : 'emc.clearQueued', { kind: t(`emc.kind.${type}`), id: r.id, n: r.recipient_count })),
                  (e) => setErr(errMsg(e, t)),
                )
              }
            >
              {t('emc.send')}
            </button>
          )}
        </div>
      </div>
    </Modal>
  );
}

function KV({ k, v }: { k: string; v: string }) {
  return (
    <div className="rounded-md bg-white/[0.03] px-2.5 py-1.5">
      <div className="truncate text-[10px] uppercase tracking-wider text-muted">{k}</div>
      <div className="truncate font-medium">{v}</div>
    </div>
  );
}
