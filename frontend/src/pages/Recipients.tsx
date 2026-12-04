import { FileUp, MapPin, Plus, ShieldAlert, Trash2 } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { Card, Drawer, Empty, PageHeader, SimTag } from '../components/ui';
import { useFetch } from '../hooks/useData';
import { roleAtLeast, useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { api, ApiError } from '../services/api';
import type { AlertPolicy, Geofence, RecipientItem } from '../types/advanced';

const GROUPS = ['EMPLOYEE', 'ADMINISTRATION', 'SECURITY', 'VISITOR', 'COORDINATOR'] as const;
const CHANNELS = ['sms', 'push', 'email', 'in_app'] as const;
const GEO_COLOR: Record<string, string> = { INSIDE_BUILDING: '#FF6B3D', NEAR_BUILDING: '#FFBD45', OUTSIDE_GEOFENCE: '#21C98B', LOCATION_UNKNOWN: '#94A7BC' };

const msgOf = (e: unknown) => {
  if (!(e instanceof ApiError)) return String(e);
  try {
    const d = JSON.parse(e.message);
    return d.message ?? e.message;
  } catch {
    return e.message;
  }
};

export default function Recipients() {
  const t = useT();
  const user = useStore((s) => s.user);
  const bid = useStore((s) => s.buildingId);
  const requireAuth = useStore((s) => s.requireAuth);
  const isAdmin = roleAtLeast(user, 'ADMIN');
  const isOperator = roleAtLeast(user, 'OPERATOR');
  const [group, setGroup] = useState('');
  const { data, reload, error } = useFetch<{ items: RecipientItem[]; counts: Record<string, number>; contact_data: string }>(
    isOperator && bid ? `/api/buildings/${bid}/recipients${group ? `?group=${group}` : ''}` : null,
    [user?.id],
  );
  const [addOpen, setAddOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (!user || !isOperator) {
    return (
      <div>
        <PageHeader title={t('rcp.title')} subtitle={t('rcp.subtitle')} />
        <Card>
          <Empty>
            <div className="space-y-3">
              <p>Recipient contact data is restricted to operators and administrators.</p>
              {!user && <button className="btn-primary" onClick={() => requireAuth(() => undefined)}>{t('top.signIn')}</button>}
            </div>
          </Empty>
        </Card>
      </div>
    );
  }

  const patch = async (id: number, body: Record<string, unknown>) => {
    setErr(null);
    try {
      await api(`/api/recipients/${id}`, { method: 'PATCH', json: body });
      reload();
    } catch (e) {
      setErr(msgOf(e));
    }
  };

  const simulate = async (r: RecipientItem, v: string) => {
    setErr(null);
    try {
      await api(`/api/buildings/${bid}/geo/simulate`, { method: 'POST', json: { recipient_id: r.id, distance_m: v === '' ? null : Number(v), accuracy_m: 15 } });
      reload();
    } catch (e) {
      setErr(msgOf(e));
    }
  };

  const items = data?.items ?? [];
  return (
    <div>
      <PageHeader
        title={t('rcp.title')}
        subtitle={t('rcp.subtitle')}
        actions={
          isAdmin && (
            <>
              <button className="btn-ghost" onClick={() => setImportOpen(true)}>
                <FileUp size={15} /> {t('rcp.import')}
              </button>
              <button className="btn-primary" onClick={() => setAddOpen(true)}>
                <Plus size={15} /> {t('rcp.add')}
              </button>
            </>
          )
        }
      />
      <div className="mb-4 flex items-start gap-2 rounded-lg border border-line bg-panel/60 px-4 py-3 text-xs text-muted">
        <ShieldAlert size={15} className="mt-0.5 shrink-0 text-cyan" />
        <span>
          {t('rcp.privacy')} Recipients marked <b className="text-cyan">SIMULATED</b> are demo records: messages to them are never sent to a real provider. Contact data shown: <b>{data?.contact_data ?? '…'}</b>.
        </span>
      </div>
      {(err || error) && <div className="mb-4 rounded-lg bg-crit/10 px-4 py-3 text-sm text-crit">{err ?? error}</div>}

      <div className="grid gap-5 2xl:grid-cols-[minmax(0,1fr)_400px]">
        <Card
          title={`${items.length} recipients · ${data?.counts.consent_granted ?? 0} consented`}
          actions={
            <select className="input w-auto py-1 text-xs" value={group} onChange={(e) => setGroup(e.target.value)} aria-label="Group">
              <option value="">All groups</option>
              {GROUPS.map((g) => <option key={g}>{g}</option>)}
            </select>
          }
          bodyClass="max-h-[70vh] overflow-auto"
        >
          <table className="table-base min-w-[980px]" data-testid="recipients-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Group</th>
                <th>Floor</th>
                <th>Contact</th>
                <th>Lang</th>
                <th>{t('emc.channels')}</th>
                <th>{t('rcp.consent')}</th>
                <th>{t('rcp.location')}</th>
                {isAdmin && <th />}
              </tr>
            </thead>
            <tbody>
              {items.map((r) => {
                const cls = r.location?.classification ?? 'LOCATION_UNKNOWN';
                return (
                  <tr key={r.id}>
                    <td>
                      <div className="flex items-center gap-2 font-medium">
                        {r.full_name} {r.is_simulated && <SimTag />}
                      </div>
                      <div className="text-[11px] text-muted">{r.role_title || r.zone || '—'}</div>
                    </td>
                    <td className="text-xs">{r.group}</td>
                    <td>{r.floor_number ?? '—'}</td>
                    <td className="font-mono text-xs">
                      <div>{r.phone ?? '—'}</div>
                      {r.email && <div className="text-muted">{r.email}</div>}
                    </td>
                    <td className="uppercase">{r.language}</td>
                    <td className="text-xs">{r.channels.join(', ')}</td>
                    <td>
                      {isAdmin ? (
                        <select className="rounded-md border border-line bg-panel px-1.5 py-1 text-xs" value={r.consent_status} onChange={(e) => patch(r.id, { consent_status: e.target.value })}>
                          {['GRANTED', 'PENDING', 'WITHDRAWN'].map((c) => <option key={c}>{c}</option>)}
                        </select>
                      ) : (
                        <span className="text-xs">{r.consent_status}</span>
                      )}
                    </td>
                    <td>
                      <div className="flex items-center gap-2">
                        <span className="chip" style={{ color: GEO_COLOR[cls], background: `${GEO_COLOR[cls]}18` }}>{t(`geo.${cls}`)}</span>
                        {r.location?.distance_m != null && <span className="font-mono text-[11px] text-muted">{Math.round(r.location.distance_m)}±{Math.round(r.location.accuracy_m ?? 0)} m</span>}
                      </div>
                      {r.location?.source === 'simulated' && <div className="mt-0.5 text-[10px] text-cyan">simulated location</div>}
                      {isAdmin && r.is_simulated && (
                        <select className="mt-1 rounded-md border border-line bg-panel px-1.5 py-0.5 text-[11px] text-muted" value="" onChange={(e) => e.target.value !== 'x' && simulate(r, e.target.value)} title={t('rcp.simulateLoc')} aria-label={t('rcp.simulateLoc')}>
                          <option value="x">{t('rcp.simulateLoc')}…</option>
                          <option value="10">inside (10 m)</option>
                          <option value="75">near (75 m)</option>
                          <option value="400">400 m</option>
                          <option value="900">900 m</option>
                          <option value="">unknown</option>
                        </select>
                      )}
                    </td>
                    {isAdmin && (
                      <td>
                        <button className="rounded p-1.5 text-muted hover:text-crit" title="Delete (erases personal data)" onClick={() => window.confirm(`Delete ${r.full_name} and erase their contact data?`) && api(`/api/recipients/${r.id}`, { method: 'DELETE' }).then(reload, (e) => setErr(msgOf(e)))}>
                          <Trash2 size={15} />
                        </button>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!items.length && <Empty>No recipients for this building yet.</Empty>}
        </Card>

        <div className="space-y-5">
          {bid && <GeofenceEditor bid={bid} isAdmin={isAdmin} />}
          {bid && <PolicyEditor bid={bid} isAdmin={isAdmin} />}
        </div>
      </div>

      <Drawer open={addOpen} onClose={() => setAddOpen(false)} title={t('rcp.add')}>
        {bid && <AddRecipient bid={bid} onDone={() => { setAddOpen(false); reload(); }} />}
      </Drawer>
      <Drawer open={importOpen} onClose={() => setImportOpen(false)} title={t('rcp.import')}>
        {bid && <ImportCsv bid={bid} onDone={reload} />}
      </Drawer>
    </div>
  );
}

function AddRecipient({ bid, onDone }: { bid: number; onDone: () => void }) {
  const [f, setF] = useState({ full_name: '', phone: '', email: '', floor_number: '', zone: '', group: 'EMPLOYEE', role_title: '', language: 'ru', channels: ['sms'] as string[], consent_status: 'PENDING', is_simulated: false });
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api(`/api/buildings/${bid}/recipients`, { method: 'POST', json: { ...f, phone: f.phone || null, email: f.email || null, floor_number: f.floor_number === '' ? null : Number(f.floor_number) } });
      onDone();
    } catch (e2) {
      setErr(msgOf(e2));
    }
  };
  const set = (k: string, v: unknown) => setF((x) => ({ ...x, [k]: v }));
  return (
    <form onSubmit={submit} className="space-y-3 text-sm">
      <div><label className="label">Full name</label><input className="input" required value={f.full_name} onChange={(e) => set('full_name', e.target.value)} /></div>
      <div className="grid grid-cols-2 gap-3">
        <div><label className="label">Phone (E.164, e.g. +7 701 …)</label><input className="input" value={f.phone} onChange={(e) => set('phone', e.target.value)} placeholder="+7…" /></div>
        <div><label className="label">Email</label><input className="input" type="email" value={f.email} onChange={(e) => set('email', e.target.value)} /></div>
        <div><label className="label">Floor</label><input className="input" type="number" value={f.floor_number} onChange={(e) => set('floor_number', e.target.value)} /></div>
        <div><label className="label">Zone / room</label><input className="input" value={f.zone} onChange={(e) => set('zone', e.target.value)} /></div>
        <div><label className="label">Group</label><select className="input" value={f.group} onChange={(e) => set('group', e.target.value)}>{GROUPS.map((g) => <option key={g}>{g}</option>)}</select></div>
        <div><label className="label">Language</label><select className="input" value={f.language} onChange={(e) => set('language', e.target.value)}><option value="kk">Қазақша</option><option value="ru">Русский</option><option value="en">English</option></select></div>
        <div className="col-span-2"><label className="label">Role / title</label><input className="input" value={f.role_title} onChange={(e) => set('role_title', e.target.value)} /></div>
      </div>
      <div>
        <label className="label">Channels</label>
        <div className="flex flex-wrap gap-3">
          {CHANNELS.map((c) => (
            <label key={c} className="flex items-center gap-1.5 text-xs">
              <input type="checkbox" checked={f.channels.includes(c)} onChange={(e) => set('channels', e.target.checked ? [...f.channels, c] : f.channels.filter((x) => x !== c))} /> {c}
            </label>
          ))}
        </div>
      </div>
      <div>
        <label className="label">Consent to receive emergency messages</label>
        <select className="input" value={f.consent_status} onChange={(e) => set('consent_status', e.target.value)}>
          <option value="PENDING">PENDING - not yet given</option>
          <option value="GRANTED">GRANTED - recorded consent / legal basis</option>
          <option value="WITHDRAWN">WITHDRAWN</option>
        </select>
      </div>
      <label className="flex items-center gap-2 text-xs text-muted">
        <input type="checkbox" checked={f.is_simulated} onChange={(e) => set('is_simulated', e.target.checked)} /> Simulated demo recipient (never sent to a real provider)
      </label>
      {err && <div className="rounded-md bg-crit/10 px-3 py-2 text-crit">{err}</div>}
      <p className="text-[11px] text-muted">Store only the data needed for emergency notification. The phone number is validated and normalised; it is never used to locate the person.</p>
      <button className="btn-primary w-full">Save recipient</button>
    </form>
  );
}

function ImportCsv({ bid, onDone }: { bid: number; onDone: () => void }) {
  const [csv, setCsv] = useState('full_name,phone,email,floor,zone,group,role,language,channels,consent\n');
  const [sim, setSim] = useState(true);
  const [res, setRes] = useState<{ created: number; errors: { row: number; error: string }[] | string[]; error_count: number } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="space-y-3 text-sm">
      <p className="text-xs text-muted">Columns: full_name, phone, email, floor, zone, group, role, language (kk/ru/en), channels (sms|push|email), consent (GRANTED/PENDING/WITHDRAWN). Max 2000 rows. Invalid phone numbers are rejected per row.</p>
      <input type="file" accept=".csv,text/csv" className="block w-full text-xs" onChange={async (e) => { const fl = e.target.files?.[0]; if (fl) setCsv(await fl.text()); }} />
      <textarea className="input h-56 font-mono text-xs" value={csv} onChange={(e) => setCsv(e.target.value)} />
      <label className="flex items-center gap-2 text-xs text-muted">
        <input type="checkbox" checked={sim} onChange={(e) => setSim(e.target.checked)} /> Mark imported rows as simulated demo recipients
      </label>
      {err && <div className="rounded-md bg-crit/10 px-3 py-2 text-crit">{err}</div>}
      {res && (
        <div className="rounded-md bg-white/5 px-3 py-2 text-xs">
          <div className="text-ok">{res.created} created</div>
          {res.error_count > 0 && <div className="text-warn">{res.error_count} rejected</div>}
          <ul className="mt-1 max-h-32 overflow-y-auto text-muted">
            {res.errors.map((x, i) => <li key={i}>{typeof x === 'string' ? x : `row ${x.row}: ${x.error}`}</li>)}
          </ul>
        </div>
      )}
      <button
        className="btn-primary w-full"
        onClick={async () => {
          setErr(null);
          try {
            setRes(await api(`/api/buildings/${bid}/recipients/import`, { method: 'POST', json: { csv, simulated: sim } }));
            onDone();
          } catch (e) {
            setErr(msgOf(e));
          }
        }}
      >
        Import
      </button>
    </div>
  );
}

function GeofenceEditor({ bid, isAdmin }: { bid: number; isAdmin: boolean }) {
  const t = useT();
  const { data, setData } = useFetch<{ building: { latitude: number | null; longitude: number | null }; geofences: Geofence[]; limits: Record<string, number> }>(`/api/buildings/${bid}/geofences`, []);
  const [msg, setMsg] = useState<string | null>(null);
  if (!data) return null;
  const upd = (i: number, k: keyof Geofence, v: unknown) => setData({ ...data, geofences: data.geofences.map((g, j) => (j === i ? { ...g, [k]: v } : g)) });
  return (
    <Card title={<span className="flex items-center gap-2"><MapPin size={14} /> {t('rcp.geofences')}</span>}>
      {data.building.latitude == null ? (
        <p className="text-sm text-warn">The building has no coordinates - geolocation classification is unavailable (everyone is LOCATION_UNKNOWN).</p>
      ) : (
        <p className="mb-3 font-mono text-xs text-muted">Centre {data.building.latitude.toFixed(5)}, {data.building.longitude?.toFixed(5)}</p>
      )}
      <table className="w-full text-xs">
        <thead className="text-left text-muted">
          <tr><th className="pb-1.5">Zone</th><th>Radius m</th><th>Policy</th><th>On</th></tr>
        </thead>
        <tbody>
          {data.geofences.map((g, i) => (
            <tr key={g.zone_type} className="border-t border-line/50">
              <td className="py-1.5">{g.zone_type.replace(/_/g, ' ')}</td>
              <td><input type="number" disabled={!isAdmin} className="w-20 rounded border border-line bg-panel px-1.5 py-0.5" value={g.radius} onChange={(e) => upd(i, 'radius', Number(e.target.value))} /></td>
              <td>
                <select disabled={!isAdmin} className="rounded border border-line bg-panel px-1 py-0.5" value={g.policy} onChange={(e) => upd(i, 'policy', e.target.value)}>
                  {['IMMEDIATE', 'WARNING', 'NONE'].map((p) => <option key={p}>{p}</option>)}
                </select>
              </td>
              <td><input type="checkbox" disabled={!isAdmin} checked={g.enabled} onChange={(e) => upd(i, 'enabled', e.target.checked)} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-[11px] leading-snug text-muted">
        Conservative classification: distance minus GPS accuracy is compared with the radii, so an uncertain fix near the boundary counts as inside/near - never as "safely outside". Fixes older than {data.limits.max_age_minutes} min or less accurate than {data.limits.max_accuracy_m} m are UNKNOWN. Derived data is deleted after {data.limits.retention_hours} h.
      </p>
      {isAdmin && (
        <button className="btn-ghost mt-3 w-full" onClick={() => api(`/api/buildings/${bid}/geofences`, { method: 'PUT', json: data.geofences.map(({ zone_type, radius, enabled, policy }) => ({ zone_type, radius, enabled, policy })) }).then((d: any) => { setData(d); setMsg('Saved'); }, (e) => setMsg(msgOf(e)))}>
          {t('des.save')}
        </button>
      )}
      {msg && <div className="mt-2 text-xs text-muted">{msg}</div>}
    </Card>
  );
}

function PolicyEditor({ bid, isAdmin }: { bid: number; isAdmin: boolean }) {
  const t = useT();
  const { data } = useFetch<AlertPolicy>(`/api/buildings/${bid}/alert-policy`, []);
  const [p, setP] = useState<AlertPolicy | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => setP(data), [data]);
  if (!p || !data) return null;
  const toggleList = (k: 'staff_groups' | 'staff_channels' | 'evacuation_channels', v: string, on: boolean) => setP({ ...p, [k]: on ? [...p[k], v] : p[k].filter((x) => x !== v) });
  const save = async () => {
    setMsg(null);
    const body: Record<string, unknown> = {
      auto_staff_alert: p.auto_staff_alert,
      staff_groups: p.staff_groups,
      staff_channels: p.staff_channels,
      anomaly_staff_notice: p.anomaly_staff_notice,
      procedure_reference: p.procedure_reference,
      evacuation_channels: p.evacuation_channels,
      rate_limit_per_recipient: p.rate_limit_per_recipient,
      rate_limit_window_minutes: p.rate_limit_window_minutes,
    };
    if (p.auto_evacuation_enabled !== data.auto_evacuation_enabled) {
      body.auto_evacuation_enabled = p.auto_evacuation_enabled;
      body.confirm = confirm;
    }
    try {
      const r = await api<AlertPolicy>(`/api/buildings/${bid}/alert-policy`, { method: 'PUT', json: body });
      setP(r);
      setConfirm(false);
      setMsg('Policy saved');
    } catch (e) {
      setMsg(msgOf(e));
    }
  };
  return (
    <Card title={t('emc.policy')}>
      <fieldset disabled={!isAdmin} className="space-y-3 text-xs">
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-0.5" checked={p.auto_staff_alert} onChange={(e) => setP({ ...p, auto_staff_alert: e.target.checked })} />
          <span>Automatically alert safety staff when an emergency is <b>verified</b> (rule engine CRITICAL or operator).</span>
        </label>
        <div className="flex flex-wrap gap-2 pl-5">
          {GROUPS.map((g) => (
            <label key={g} className="flex items-center gap-1"><input type="checkbox" checked={p.staff_groups.includes(g)} onChange={(e) => toggleList('staff_groups', g, e.target.checked)} /> {g}</label>
          ))}
        </div>
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-0.5" checked={p.anomaly_staff_notice} onChange={(e) => setP({ ...p, anomaly_staff_notice: e.target.checked })} />
          <span>ML anomaly → in-app notice to SECURITY only (never SMS, never mass alerts).</span>
        </label>
        <div className="rounded-md border border-crit/30 bg-crit/5 p-3">
          <label className="flex items-start gap-2 font-medium text-ink">
            <input type="checkbox" className="mt-0.5" checked={p.auto_evacuation_enabled} onChange={(e) => setP({ ...p, auto_evacuation_enabled: e.target.checked })} />
            Automatic mass evacuation alert on a verified emergency
          </label>
          <p className="mt-1 text-muted">Disabled by default. Enable only after the building's authorised emergency procedure and triggering conditions are approved.</p>
          <input className="input mt-2 text-xs" placeholder="Procedure reference (e.g. EP-2026-03, approved by …)" value={p.procedure_reference} onChange={(e) => setP({ ...p, procedure_reference: e.target.value })} />
          {p.auto_evacuation_enabled && !data.auto_evacuation_enabled && (
            <label className="mt-2 flex items-start gap-2 text-warn">
              <input type="checkbox" className="mt-0.5" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />I confirm the procedure is approved and I am authorised to enable automatic evacuation alerts.
            </label>
          )}
          {data.auto_evacuation_approved_by && <p className="mt-1 text-muted">Enabled by {data.auto_evacuation_approved_by} at {data.auto_evacuation_approved_at?.slice(0, 16).replace('T', ' ')}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          Rate limit: <input type="number" className="w-14 rounded border border-line bg-panel px-1 py-0.5" value={p.rate_limit_per_recipient} onChange={(e) => setP({ ...p, rate_limit_per_recipient: Number(e.target.value) })} /> messages / recipient per
          <input type="number" className="w-14 rounded border border-line bg-panel px-1 py-0.5" value={p.rate_limit_window_minutes} onChange={(e) => setP({ ...p, rate_limit_window_minutes: Number(e.target.value) })} /> min
        </div>
      </fieldset>
      {isAdmin && <button className="btn-ghost mt-3 w-full" onClick={save}>{t('des.save')}</button>}
      {msg && <div className="mt-2 text-xs text-muted">{msg}</div>}
    </Card>
  );
}
