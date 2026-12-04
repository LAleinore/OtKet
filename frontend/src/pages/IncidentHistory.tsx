import { Download } from 'lucide-react';
import { useMemo, useState } from 'react';
import { Card, Drawer, Empty, IncidentStatusBadge, PageHeader, RiskBar, SeverityBadge, SimTag, StatusBadge } from '../components/ui';
import { useFetch } from '../hooks/useData';
import { useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { download } from '../services/api';
import type { EventItem, Incident } from '../types';
import { eventLabel, fmtSmoke, fmtTemp, fmtTime, SEVERITY_COLOR } from '../utils/format';
import { Select } from './Sensors';

const INCIDENT_TYPES = ['critical_alert', 'warning', 'sensor_fault', 'ai_anomaly'];
const EVENT_TYPES = ['fire_simulation', 'emergency_alert', 'warning_alert', 'anomaly_detected', 'ai_classification', 'temperature_anomaly', 'smoke_increase', 'sensor_connection_lost', 'sensor_activated', 'acknowledged', 'resolved', 'simulation_reset', 'status_normal'];

function toIso(local: string) {
  return local ? new Date(local).toISOString() : '';
}

export default function IncidentHistory() {
  const t = useT();
  const rooms = useStore((s) => s.rooms);
  const version = useStore((s) => s.incidentsVersion);
  const [tab, setTab] = useState<'incidents' | 'events'>('incidents');
  const [severity, setSeverity] = useState('');
  const [status, setStatus] = useState('');
  const [floor, setFloor] = useState('');
  const [room, setRoom] = useState('');
  const [type, setType] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [sel, setSel] = useState<number | null>(null);
  const floorsList = useMemo(() => [...new Set(rooms.map((r) => r.floor_number))].sort((a, b) => a - b), [rooms]);

  const qs = useMemo(() => {
    const p = new URLSearchParams();
    if (severity) p.set('severity', severity);
    if (tab === 'incidents' && status) p.set('status', status);
    if (floor) p.set('floor', floor);
    if (room) p.set('room_id', room);
    if (type) p.set(tab === 'incidents' ? 'event_type' : 'event_type', type);
    if (from) p.set('start', toIso(from));
    if (to) p.set('end', toIso(to));
    return p.toString();
  }, [severity, status, floor, room, type, from, to, tab]);

  const { data: incidents } = useFetch<Incident[]>(tab === 'incidents' ? `/api/incidents?${qs}&limit=500` : null, [version]);
  const { data: events } = useFetch<EventItem[]>(tab === 'events' ? `/api/events?${qs}&limit=500` : null, [version], { every: 6000 });
  const { data: detail } = useFetch<Incident>(sel ? `/api/incidents/${sel}` : null, [sel, version]);

  const clear = () => {
    setSeverity(''); setStatus(''); setFloor(''); setRoom(''); setType(''); setFrom(''); setTo('');
  };

  return (
    <div>
      <PageHeader
        title={t('inc.title')}
        subtitle={t('ih.subtitle')}
        actions={
          <button className="btn-ghost" onClick={() => download(tab === 'incidents' ? `/api/incidents/export?${qs}` : `/api/analytics/export?kind=events${from ? `&start=${toIso(from)}` : ''}${to ? `&end=${toIso(to)}` : ''}`, tab === 'incidents' ? 'fireguard360_incidents.csv' : 'fireguard360_events.csv')}>
            <Download size={15} /> {t('common.export')}
          </button>
        }
      />
      <div className="mb-3 flex rounded-lg border border-line bg-panel/70 p-0.5 text-sm" role="tablist" style={{ width: 'fit-content' }}>
        {(['incidents', 'events'] as const).map((k) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => { setTab(k); setType(''); }} className={`rounded-md px-4 py-1.5 ${tab === k ? 'bg-primary text-white' : 'text-muted hover:text-ink'}`}>
            {k === 'incidents' ? t('inc.incidents') : t('inc.events')}
          </button>
        ))}
      </div>
      <Card bodyClass="p-0">
        <div className="flex flex-wrap items-end gap-2 border-b border-line/60 p-4">
          <Select value={severity} onChange={setSeverity} label={t('common.severity')} options={['CRITICAL', 'WARNING', 'INFO'].map((x) => [x, t(`sev.${x}`)])} />
          {tab === 'incidents' && <Select value={status} onChange={setStatus} label={t('common.status')} options={['ACTIVE', 'ACKNOWLEDGED', 'RESOLVED'].map((x) => [x, t(`inc.${x}`)])} />}
          <Select value={floor} onChange={setFloor} label={t('common.floor')} options={floorsList.map((n) => [String(n), ` ${n}`])} />
          <Select value={room} onChange={setRoom} label={t('common.room')} options={rooms.map((r) => [String(r.id), `F${r.floor_number} · ${r.name}`])} />
          <Select value={type} onChange={setType} label={t('ih.eventType')} options={(tab === 'incidents' ? INCIDENT_TYPES : EVENT_TYPES).map((x) => [x, eventLabel(x)])} />
          <label className="text-xs">
            <span className="label">{t('common.from')}</span>
            <input type="datetime-local" className="input py-1.5" value={from} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label className="text-xs">
            <span className="label">{t('common.to')}</span>
            <input type="datetime-local" className="input py-1.5" value={to} onChange={(e) => setTo(e.target.value)} />
          </label>
          <button className="btn-ghost text-xs" onClick={clear}>{t('common.reset')}</button>
        </div>
        <div className="overflow-x-auto">
          {tab === 'incidents' ? (
            <table className="table-base min-w-[960px]" data-testid="incident-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>{t('common.time')}</th>
                  <th>{t('common.severity')}</th>
                  <th>{t('common.type')}</th>
                  <th>{t('ih.location')}</th>
                  <th>{t('ih.tempSmoke')}</th>
                  <th>{t('ih.ai')}</th>
                  <th>{t('ih.risk')}</th>
                  <th>{t('common.status')}</th>
                </tr>
              </thead>
              <tbody>
                {(incidents ?? []).map((i) => (
                  <tr key={i.id} className="cursor-pointer" onClick={() => setSel(i.id)}>
                    <td className="font-mono text-xs">{i.code}</td>
                    <td className="text-xs">{fmtTime(i.timestamp, true)}</td>
                    <td><SeverityBadge severity={i.severity} /></td>
                    <td className="text-xs">{eventLabel(i.event_type)}</td>
                    <td className="text-xs">F{i.floor_number} · {i.room_name}</td>
                    <td className="font-mono text-xs">{fmtTemp(i.temperature)} / {fmtSmoke(i.smoke)}</td>
                    <td className="text-xs">{i.ai_prediction ?? '—'}</td>
                    <td className="text-xs font-mono">{i.risk_score?.toFixed(0) ?? '—'}</td>
                    <td><IncidentStatusBadge status={i.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <table className="table-base min-w-[860px]" data-testid="event-table">
              <thead>
                <tr>
                  <th>{t('common.time')}</th>
                  <th>{t('common.severity')}</th>
                  <th>{t('common.type')}</th>
                  <th>{t('common.room')}</th>
                  <th>{t('ih.message')}</th>
                </tr>
              </thead>
              <tbody>
                {(events ?? []).map((e) => (
                  <tr key={e.id}>
                    <td className="whitespace-nowrap text-xs">{fmtTime(e.timestamp, true)}</td>
                    <td><span className="chip" style={{ color: SEVERITY_COLOR[e.severity], background: `${SEVERITY_COLOR[e.severity]}18` }}>{t(`sev.${e.severity}`)}</span></td>
                    <td className="whitespace-nowrap text-xs">{eventLabel(e.event_type)}</td>
                    <td className="text-xs">{e.room_name ?? '—'}</td>
                    <td className="text-xs">{e.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {tab === 'incidents' && incidents && !incidents.length && <Empty>{t('ih.noIncidents')}</Empty>}
          {tab === 'events' && events && !events.length && <Empty>{t('ih.noEvents')}</Empty>}
          {((tab === 'incidents' && !incidents) || (tab === 'events' && !events)) && <Empty>{t('common.loading')}</Empty>}
        </div>
      </Card>

      <Drawer open={sel !== null} onClose={() => setSel(null)} title={detail ? `${detail.code} · ${detail.title}` : ''} width={560}>
        {detail && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap gap-2">
              <SeverityBadge severity={detail.severity} />
              <IncidentStatusBadge status={detail.status} />
              {detail.is_simulated && <SimTag />}
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Row k={t('ih.location')} v={`${detail.building_name}, ${t('common.floor')} ${detail.floor_number}, ${detail.room_name}`} />
              <Row k={t('ih.raised')} v={fmtTime(detail.timestamp, true)} />
              <Row k={t('sensor.temperature')} v={fmtTemp(detail.temperature)} />
              <Row k={t('ih.smokeIndex')} v={fmtSmoke(detail.smoke)} />
              <Row k={t('ih.acknowledged')} v={detail.acknowledged_at ? t('ih.byWhom', { time: fmtTime(detail.acknowledged_at, true), who: detail.acknowledged_by ?? '' }) : '—'} />
              <Row k={t('ih.resolved')} v={detail.resolved_at ? t('ih.byWhom', { time: fmtTime(detail.resolved_at, true), who: detail.resolved_by ?? '' }) : '—'} />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-muted">{t('ih.ai')}:</span> <StatusBadge status={detail.ai_prediction} />
              <span className="text-muted">{t('ih.rules')}:</span> <StatusBadge status={detail.rule_result} />
            </div>
            <RiskBar value={detail.risk_score ?? 0} />
            <div className="rounded-lg border border-line/60 bg-panel/60 p-3">{detail.explanation}</div>
            <div className="rounded-lg border border-line/60 bg-panel/60 p-3 text-muted">{detail.recommended_action}</div>
            {detail.resolution_note && <div className="rounded-lg bg-ok/10 p-3 text-ok">{t('ih.note')}: {detail.resolution_note}</div>}
            {detail.timeline && (
              <ul className="space-y-1 border-l border-line pl-3 text-xs">
                {detail.timeline.map((e) => (
                  <li key={e.id}>
                    <span className="text-muted">{fmtTime(e.timestamp, true)}</span> — {e.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="rounded-md bg-white/[0.03] px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-muted">{k}</div>
      <div>{v}</div>
    </div>
  );
}
