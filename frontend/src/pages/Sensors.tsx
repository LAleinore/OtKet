import { Eye, Plug, PlugZap, Power, PowerOff, Search, Wrench } from 'lucide-react';
import { useMemo, useState } from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { chartTooltip } from '../components/RoomDetail';
import { Card, Drawer, Empty, PageHeader, StatusBadge } from '../components/ui';
import { useFetch } from '../hooks/useData';
import { roleAtLeast, useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { api } from '../services/api';
import type { SensorRow } from '../types';
import { fmtSmoke, fmtTemp, fmtTime, timeAgo } from '../utils/format';

const HEALTH = ['online', 'offline', 'maintenance', 'disabled', 'malfunction'];

export default function Sensors() {
  const t = useT();
  const { user, requireAuth } = useStore();
  const tick = useStore((s) => s.lastTick);
  const { data, reload } = useFetch<SensorRow[]>('/api/sensors', [], { onTick: true });
  const [q, setQ] = useState('');
  const [type, setType] = useState('');
  const [floor, setFloor] = useState('');
  const [room, setRoom] = useState('');
  const [health, setHealth] = useState('');
  const [alert, setAlert] = useState('');
  const [detail, setDetail] = useState<SensorRow | null>(null);
  const [err, setErr] = useState<string | null>(null);
  void tick;

  const health_of = (s: SensorRow) => (!s.enabled ? 'disabled' : s.fault ? 'malfunction' : s.status);
  const rows = useMemo(() => {
    const list = data ?? [];
    const qq = q.trim().toLowerCase();
    return list.filter(
      (s) =>
        (!qq || `${s.code} ${s.room_name} ${s.sensor_type}`.toLowerCase().includes(qq)) &&
        (!type || s.sensor_type === type) &&
        (!floor || String(s.floor_number) === floor) &&
        (!room || String(s.room_id) === room) &&
        (!health || health_of(s) === health) &&
        (!alert || (alert === 'alert' ? s.room_status !== 'NORMAL' : s.room_status === 'NORMAL')),
    );
  }, [data, q, type, floor, room, health, alert]);
  const floorsList = useMemo(() => [...new Set((data ?? []).map((s) => s.floor_number))].sort((a, b) => a - b), [data]);
  const roomsList = useMemo(() => {
    const m = new Map<number, string>();
    (data ?? []).forEach((s) => m.set(s.room_id, `F${s.floor_number} · ${s.room_name}`));
    return [...m.entries()];
  }, [data]);

  const act = (s: SensorRow, body: { enabled?: boolean; status?: string }) =>
    requireAuth(async () => {
      setErr(null);
      try {
        await api(`/api/sensors/${s.id}`, { method: 'PATCH', json: body });
        reload();
      } catch (e) {
        setErr((e as Error).message);
      }
    });
  const canAdmin = !user || roleAtLeast(user, 'ADMIN');

  const counts = useMemo(() => {
    const c = { online: 0, offline: 0, maintenance: 0, disabled: 0, malfunction: 0 } as Record<string, number>;
    (data ?? []).forEach((s) => (c[health_of(s)] = (c[health_of(s)] ?? 0) + 1));
    return c;
  }, [data]);

  return (
    <div>
      <PageHeader title={t('sensors.title')} subtitle={t('sn.subtitle')} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        {Object.entries(counts).map(([k, v]) => (
          <button key={k} onClick={() => setHealth(health === k ? '' : k)} className={`card p-3 text-left transition ${health === k ? 'ring-1 ring-primary' : ''}`}>
            <div className="text-[11px] uppercase tracking-wider text-muted">{t(`sn.h.${k}`)}</div>
            <div className={`kpi text-xl ${k === 'online' ? 'text-ok' : v ? 'text-warn' : ''}`}>{v}</div>
          </button>
        ))}
      </div>
      <Card bodyClass="p-0">
        <div className="flex flex-wrap gap-2 border-b border-line/60 p-4">
          <div className="relative min-w-[200px] flex-1">
            <Search size={15} className="absolute left-3 top-2.5 text-muted" />
            <input className="input pl-9" placeholder={`${t('common.search')}: ID, room…`} value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Select value={type} onChange={setType} label={t('common.type')} options={[['temperature', t('sensor.temperature')], ['smoke', t('sensor.smoke')]]} />
          <Select value={floor} onChange={setFloor} label={t('common.floor')} options={floorsList.map((n) => [String(n), ` ${n}`])} />
          <Select value={room} onChange={setRoom} label={t('common.room')} options={roomsList.map(([id, n]) => [String(id), n])} />
          <Select value={health} onChange={setHealth} label={t('sn.health')} options={HEALTH.map((h) => [h, t(`sn.h.${h}`)])} />
          <Select value={alert} onChange={setAlert} label={t('sn.alertStatus')} options={[['alert', t('sn.inAlert')], ['ok', t('sn.noAlert')]]} />
        </div>
        {err && <div className="border-b border-line/60 bg-crit/10 px-4 py-2 text-sm text-crit">{err}</div>}
        <div className="overflow-x-auto">
          <table className="table-base min-w-[980px]" data-testid="sensor-table">
            <thead>
              <tr>
                <th>{t('sn.id')}</th>
                <th>{t('common.type')}</th>
                <th>{t('common.building')}</th>
                <th>{t('common.floor')}</th>
                <th>{t('common.room')}</th>
                <th>{t('sn.latest')}</th>
                <th>{t('sn.health')}</th>
                <th>{t('sn.lastUpdate')}</th>
                <th className="text-right">{t('sn.actions')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => {
                const h = health_of(s);
                return (
                  <tr key={s.id}>
                    <td className="font-mono text-xs">{s.code}</td>
                    <td>{t(`sensor.${s.sensor_type}`)}</td>
                    <td className="text-xs text-muted">{s.building_name}</td>
                    <td>{s.floor_number}</td>
                    <td>
                      <div className="flex items-center gap-2">
                        {s.room_name} {s.room_status !== 'NORMAL' && <StatusBadge status={s.room_status} />}
                      </div>
                    </td>
                    <td className="font-mono">{s.sensor_type === 'temperature' ? fmtTemp(s.last_value) : fmtSmoke(s.last_value)}</td>
                    <td>
                      <span className={`chip ${h === 'online' ? 'bg-ok/10 text-ok' : 'bg-warn/10 text-warn'}`}>{t(`sn.h.${h}`)}</span>
                    </td>
                    <td className="text-xs text-muted">{timeAgo(s.last_seen)}</td>
                    <td>
                      <div className="flex justify-end gap-1">
                        <IconBtn title={t('sn.view')} onClick={() => setDetail(s)}><Eye size={15} /></IconBtn>
                        {canAdmin && (
                          <>
                            {s.enabled ? (
                              <IconBtn title={t('sn.disable')} onClick={() => act(s, { enabled: false })}><PowerOff size={15} /></IconBtn>
                            ) : (
                              <IconBtn title={t('sn.enable')} onClick={() => act(s, { enabled: true })}><Power size={15} /></IconBtn>
                            )}
                            {s.status === 'online' ? (
                              <IconBtn title={t('sn.disconnect')} onClick={() => act(s, { status: 'offline' })}><PlugZap size={15} /></IconBtn>
                            ) : (
                              <IconBtn title={t('sn.restore')} onClick={() => act(s, { status: 'online' })}><Plug size={15} /></IconBtn>
                            )}
                            {s.status !== 'maintenance' && (
                              <IconBtn title={t('sn.maintenance')} onClick={() => act(s, { status: 'maintenance' })}><Wrench size={15} /></IconBtn>
                            )}
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!rows.length && <Empty>{data ? t('sn.noMatch') : t('common.loading')}</Empty>}
        </div>
      </Card>
      <Drawer open={!!detail} onClose={() => setDetail(null)} title={detail ? `${detail.code} · ${detail.room_name}` : ''}>
        {detail && <SensorDetail sensor={(data ?? []).find((x) => x.id === detail.id) ?? detail} />}
      </Drawer>
    </div>
  );
}

function SensorDetail({ sensor }: { sensor: SensorRow }) {
  const { data } = useFetch<{ id: number; value: number; timestamp: string }[]>(`/api/sensors/${sensor.id}/readings?limit=150`, [sensor.id], { onTick: true });
  const t = useT();
  const unit = sensor.sensor_type === 'temperature' ? '°C' : t('sn.index');
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 text-sm">
        <Info k={t('common.type')} v={t(`sensor.${sensor.sensor_type}`)} />
        <Info k={t('sn.unit')} v={sensor.unit} />
        <Info k={t('sn.floorRoom')} v={`${sensor.floor_number} / ${sensor.room_name}`} />
        <Info k={t('common.status')} v={t(`sn.h.${!sensor.enabled ? 'disabled' : sensor.fault ? 'malfunction' : sensor.status}`)} />
        <Info k={t('sn.latest')} v={sensor.sensor_type === 'temperature' ? fmtTemp(sensor.last_value) : fmtSmoke(sensor.last_value)} />
        <Info k={t('sn.lastUpdate')} v={fmtTime(sensor.last_seen, true)} />
      </div>
      <div className="card p-3">
        <div className="mb-2 text-xs text-muted">{t('sn.recent', { unit })}</div>
        <div style={{ height: 220 }}>
          {data && data.length > 1 ? (
            <ResponsiveContainer>
              <LineChart data={data.map((d) => ({ t: fmtTime(d.timestamp), v: d.value }))} margin={{ top: 4, right: 6, left: -18, bottom: 0 }}>
                <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="t" tick={{ fill: '#94A7BC', fontSize: 10 }} minTickGap={50} />
                <YAxis tick={{ fill: '#94A7BC', fontSize: 10 }} domain={['auto', 'auto']} />
                <Tooltip {...chartTooltip} />
                <Line dataKey="v" name={unit} stroke={sensor.sensor_type === 'temperature' ? '#FF8A3D' : '#36D5F2'} dot={false} strokeWidth={2} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <Empty>{t('sn.noReadings')}</Empty>
          )}
        </div>
      </div>
      <div className="max-h-64 overflow-y-auto rounded-lg border border-line/60">
        <table className="table-base">
          <thead>
            <tr>
              <th>{t('common.time')}</th>
              <th>{t('sn.value')}</th>
            </tr>
          </thead>
          <tbody>
            {[...(data ?? [])].reverse().slice(0, 40).map((r) => (
              <tr key={r.id}>
                <td className="text-xs">{fmtTime(r.timestamp, true)}</td>
                <td className="font-mono text-xs">{r.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Info({ k, v }: { k: string; v: string }) {
  return (
    <div className="rounded-md bg-white/[0.03] px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-muted">{k}</div>
      <div className="capitalize">{v}</div>
    </div>
  );
}

function IconBtn({ children, title, onClick }: { children: React.ReactNode; title: string; onClick: () => void }) {
  return (
    <button title={title} aria-label={title} onClick={onClick} className="rounded-md border border-transparent p-1.5 text-muted transition hover:border-line hover:bg-white/5 hover:text-ink">
      {children}
    </button>
  );
}

export function Select({ value, onChange, label, options }: { value: string; onChange: (v: string) => void; label: string; options: string[][] }) {
  const t = useT();
  return (
    <select className="input w-auto min-w-[130px]" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label}>
      <option value="">{label}: {t('sn.all')}</option>
      {options.map(([v, l]) => (
        <option key={v} value={v}>
          {l}
        </option>
      ))}
    </select>
  );
}
