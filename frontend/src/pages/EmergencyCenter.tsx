import { AlertOctagon, CheckCheck, Flame, Gauge, PlayCircle, RotateCcw, Square, ThermometerSun, Unplug, Wind, Zap, ZapOff } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import DemoProgress from '../components/DemoProgress';
import EmergencyComms from '../components/emergency/EmergencyComms';
import QuickCallBar from '../components/emergency/QuickCallBar';
import { Card, Empty, IncidentStatusBadge, PageHeader, RiskBar, SeverityBadge, SimTag, StatusBadge } from '../components/ui';
import { useFetch } from '../hooks/useData';
import { roleAtLeast, useStore } from '../hooks/useStore';
import { useLocale, useT } from '../i18n';
import { api } from '../services/api';
import type { Incident } from '../types';
import { eventLabel, fmtSmoke, fmtTemp, fmtTime, timeAgo } from '../utils/format';

const GUIDANCE: Record<string, string[]> = {
  CRITICAL: [
    'Dispatch trained staff to verify the location immediately.',
    'If fire or smoke is confirmed: activate the building alarm and start evacuation per the floor plan.',
    'Call emergency services manually (112 / 101). This system does not call them automatically.',
    'Do not use elevators. Keep stairwell doors closed.',
    'Acknowledge the alert so other operators know it is being handled.',
  ],
  WARNING: [
    'Verify conditions on site: equipment, ventilation, possible heat or smoke sources.',
    'Keep the room under observation; escalate if readings continue to rise.',
    'Acknowledge the alert, then resolve it with a note once the cause is understood.',
  ],
  INFO: ['Review the AI anomaly in the AI Intelligence Center.', 'No immediate action required unless other indicators rise.'],
};

const GUIDANCE_RU: Record<string, string[]> = {
  CRITICAL: [
    'Немедленно направьте обученный персонал для проверки на месте.',
    'Если пожар или дым подтверждены: включите сигнализацию здания и начните эвакуацию по плану этажа.',
    'Вызовите экстренные службы вручную (112 / 101). Система не вызывает их автоматически.',
    'Не пользуйтесь лифтами. Держите двери лестничных клеток закрытыми.',
    'Подтвердите тревогу, чтобы другие операторы знали, что ею занимаются.',
  ],
  WARNING: [
    'Проверьте условия на месте: оборудование, вентиляцию, возможные источники тепла или дыма.',
    'Продолжайте наблюдение за помещением; эскалируйте, если показания растут.',
    'Подтвердите тревогу, затем закройте её с комментарием, когда причина ясна.',
  ],
  INFO: ['Изучите аномалию в ИИ-центре.', 'Срочных действий не требуется, если другие показатели не растут.'],
};

export default function EmergencyCenter() {
  const t = useT();
  const locale = useLocale((s) => s.locale);
  const guidance = locale === 'ru' ? GUIDANCE_RU : GUIDANCE;
  const { user, requireAuth, incidentsVersion, rooms: allRooms, simulation, buildingId, summary } = useStore();
  const rooms = useMemo(() => allRooms.filter((r) => r.building_id == null || buildingId == null || r.building_id === buildingId), [allRooms, buildingId]);
  useEffect(() => setRoomId(null), [buildingId]);
  const [params, setParams] = useSearchParams();
  const { data: incidents, reload } = useFetch<Incident[]>('/api/incidents?status=ACTIVE,ACKNOWLEDGED&limit=200', [incidentsVersion], { every: 5000 });
  const selectedId = Number(params.get('incident')) || null;
  const { data: detail, reload: reloadDetail } = useFetch<Incident>(selectedId ? `/api/incidents/${selectedId}` : null, [selectedId, incidentsVersion]);
  const [roomId, setRoomId] = useState<number | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [note, setNote] = useState('');

  useEffect(() => {
    if (roomId === null && rooms.length) setRoomId(rooms.find((r) => r.room_type === 'technical')?.id ?? rooms[0].id);
  }, [rooms, roomId]);
  useEffect(() => {
    if (!selectedId && incidents && incidents.length) setParams({ incident: String(sortIncidents(incidents)[0].id) }, { replace: true });
  }, [incidents, selectedId, setParams]);

  const run = (key: string, fn: () => Promise<unknown>, okText: string) =>
    requireAuth(async () => {
      setBusy(key);
      setMsg(null);
      try {
        await fn();
        setMsg({ ok: true, text: okText });
        reload();
      } catch (e) {
        setMsg({ ok: false, text: (e as Error).message });
      } finally {
        setBusy(null);
      }
    });

  const room = rooms.find((r) => r.id === roomId);
  const start = (scenario: string, label: string) =>
    run(scenario, () => api('/api/simulation/start', { method: 'POST', json: { room_id: roomId, scenario } }), t('emg.startedIn', { label, room: room?.name ?? '' }));

  const sorted = useMemo(() => sortIncidents(incidents ?? []), [incidents]);
  const canOperate = !user || roleAtLeast(user, 'OPERATOR');

  return (
    <div className="space-y-5">
      <PageHeader title={t('nav.emergency')} subtitle={t('sim.subtitle')} actions={<SimTag />} />
      <QuickCallBar incident={detail ?? sorted[0] ?? null} buildingName={summary?.building_name} />
      <EmergencyComms />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <Card title={t('sim.title')}>
          <div className="flex flex-wrap items-end gap-3">
            <div className="min-w-[220px] flex-1">
              <label className="label" htmlFor="sim-room">{t('sim.targetRoom')}</label>
              <select id="sim-room" className="input" value={roomId ?? ''} onChange={(e) => setRoomId(Number(e.target.value))}>
                {rooms.map((r) => (
                  <option key={r.id} value={r.id}>
                    {t('building.floor')} {r.floor_number} · {r.name} ({t(`status.${r.status}`)})
                  </option>
                ))}
              </select>
            </div>
            <button
              data-testid="simulate-fire"
              className="btn h-[52px] min-w-[220px] bg-gradient-to-r from-[#FF6B3D] to-crit text-base font-bold tracking-wider text-white shadow-[0_0_24px_rgba(255,75,75,0.3)] hover:brightness-110"
              disabled={!!busy || !roomId}
              onClick={() => start('combined_fire', t('sim.combined'))}
            >
              <Flame size={20} /> {t('sim.fire')}
            </button>
          </div>
          <div className="mt-4 grid grid-cols-2 gap-2 md:grid-cols-4">
            <SimBtn icon={<ThermometerSun size={15} />} label={t('sim.gradual')} onClick={() => start('gradual_overheat', t('sim.gradual'))} busy={busy === 'gradual_overheat'} />
            <SimBtn icon={<Gauge size={15} />} label={t('sim.rapid')} onClick={() => start('rapid_overheat', t('sim.rapid'))} busy={busy === 'rapid_overheat'} />
            <SimBtn icon={<Wind size={15} />} label={t('sim.smoke')} onClick={() => start('smoke_gradual', t('sim.smoke'))} busy={busy === 'smoke_gradual'} />
            <SimBtn icon={<Zap size={15} />} label={t('sim.smokeSudden')} onClick={() => start('smoke_sudden', t('sim.smokeSudden'))} busy={busy === 'smoke_sudden'} />
            <SimBtn icon={<Flame size={15} />} label={t('sim.combined')} onClick={() => start('combined_fire', t('sim.combined'))} busy={busy === 'combined_fire'} />
            <SimBtn icon={<ZapOff size={15} />} label={t('sim.failure')} onClick={() => start('sensor_malfunction', t('sim.failure'))} busy={busy === 'sensor_malfunction'} />
            <SimBtn icon={<Unplug size={15} />} label={t('sim.disconnect')} onClick={() => start('sensor_disconnect', t('sim.disconnect'))} busy={busy === 'sensor_disconnect'} />
            <SimBtn
              icon={<Square size={15} />}
              label={t('sim.stop')}
              onClick={() => run('stop', () => api('/api/simulation/stop', { method: 'POST', json: {} }), t('emg.stopped'))}
              busy={busy === 'stop'}
              tone="warn"
            />
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-line/60 pt-3">
            <div className="text-xs text-muted">
              {simulation?.active_scenarios.length ? (
                <span>
                  {t('sim.active')}:{' '}
                  {simulation.active_scenarios.map((s) => (
                    <span key={s.room_id} className="mr-2 inline-flex items-center gap-1 rounded bg-cyan/10 px-1.5 py-0.5 text-cyan">
                      {s.room_name}: {s.label} · {s.elapsed_seconds.toFixed(0)}s
                    </span>
                  ))}
                </span>
              ) : (
                t('sim.noneActive')
              )}
            </div>
            <button
              className="btn-ghost text-xs"
              data-testid="reset-simulation"
              disabled={!!busy}
              onClick={() => run('reset', () => api('/api/simulation/reset', { method: 'POST' }), t('emg.resetDone'))}
            >
              <RotateCcw size={14} /> {t('sim.reset')}
            </button>
          </div>
          {msg && <div className={`mt-3 rounded-md px-3 py-2 text-sm ${msg.ok ? 'bg-ok/10 text-ok' : 'bg-crit/10 text-crit'}`}>{msg.text}</div>}
        </Card>

        <div className="space-y-5">
          <Card title={t('demo.title')}>
            <p className="text-sm text-muted">{t('demo.desc')}</p>
            <button
              className="btn-primary mt-3 w-full"
              disabled={!!busy}
              onClick={() => run('demo', () => api('/api/simulation/demo', { method: 'POST', json: {} }), t('emg.demoStarted'))}
            >
              <PlayCircle size={16} /> {t('top.demo')}
            </button>
          </Card>
          <DemoProgress always />
        </div>
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <Card title={`${t('emg.active')} (${sorted.length})`} bodyClass="max-h-[640px] overflow-y-auto p-2">
          {sorted.length === 0 ? (
            <Empty>{t('emg.noActive')}</Empty>
          ) : (
            <ul className="space-y-1.5" data-testid="active-alerts">
              {sorted.map((i) => (
                <li key={i.id}>
                  <button
                    onClick={() => setParams({ incident: String(i.id) })}
                    className={`w-full rounded-lg border px-3 py-2.5 text-left transition ${selectedId === i.id ? 'border-primary/60 bg-primary/10' : 'border-transparent hover:bg-white/[0.03]'} ${i.severity === 'CRITICAL' && i.status === 'ACTIVE' ? 'shadow-glowc' : ''}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2">
                        <SeverityBadge severity={i.severity} />
                        <span className="font-mono text-xs text-muted">{i.code}</span>
                      </span>
                      <IncidentStatusBadge status={i.status} />
                    </div>
                    <div className="mt-1.5 text-sm font-medium">{i.title}</div>
                    <div className="mt-0.5 flex justify-between text-xs text-muted">
                      <span>
                        {i.building_name} · F{i.floor_number} · {i.room_name}
                      </span>
                      <span>{timeAgo(i.timestamp)}</span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title={t('common.details')}>
          {!detail ? (
            <Empty>{sorted.length ? t('common.loading') : t('emg.noActive')}</Empty>
          ) : (
            <div className="space-y-4" data-testid="alert-detail">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <SeverityBadge severity={detail.severity} />
                    <IncidentStatusBadge status={detail.status} />
                    {detail.is_simulated && <SimTag />}
                  </div>
                  <div className="mt-2 text-lg font-semibold">{detail.title}</div>
                  <div className="text-sm text-muted">
                    {detail.code} · {eventLabel(detail.event_type)} · {fmtTime(detail.timestamp, true)}
                  </div>
                </div>
                {canOperate && detail.status !== 'RESOLVED' && (
                  <div className="flex gap-2">
                    {detail.status === 'ACTIVE' && (
                      <button className="btn-warn" onClick={() => run('ack', () => api(`/api/incidents/${detail.id}/acknowledge`, { method: 'POST' }).then(reloadDetail), t('emg.acked', { code: detail.code }))}>
                        <CheckCheck size={15} /> {t('emg.ack')}
                      </button>
                    )}
                    <button className="btn-primary" onClick={() => run('resolve', () => api(`/api/incidents/${detail.id}/resolve`, { method: 'POST', json: { note } }).then(() => { setNote(''); reloadDetail(); }), t('emg.resolved', { code: detail.code }))}>
                      {t('emg.resolve')}
                    </button>
                  </div>
                )}
              </div>

              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <KV k={t('common.building')} v={detail.building_name ?? '—'} />
                <KV k={t('common.floor')} v={String(detail.floor_number ?? '—')} />
                <KV k={t('common.room')} v={detail.room_name ?? '—'} />
                <KV k={t('common.time')} v={fmtTime(detail.timestamp)} />
                <KV k={t('room.temperature')} v={fmtTemp(detail.temperature)} hot={detail.severity === 'CRITICAL'} />
                <KV k={t('room.smoke')} v={fmtSmoke(detail.smoke)} />
                <KV k={t('emg.aiPrediction')} v={detail.ai_prediction ? `${detail.ai_prediction} (${((detail.ai_confidence ?? 0) * 100).toFixed(0)}%)` : '—'} />
                <KV k={t('emg.anomalyScore')} v={detail.anomaly_score != null ? detail.anomaly_score.toFixed(2) : '—'} />
              </div>
              <div>
                <div className="mb-1 text-xs text-muted">{t('room.risk')}</div>
                <RiskBar value={detail.risk_score ?? 0} />
              </div>
              <div className="grid gap-3 md:grid-cols-2">
                <div className="rounded-lg border border-line/60 bg-panel/60 p-3">
                  <div className="mb-1 flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-muted">
                    {t('room.rule')} <StatusBadge status={detail.rule_result} />
                  </div>
                  {detail.rule_reasons.length ? (
                    <ul className="space-y-1 text-sm">
                      {detail.rule_reasons.map((r) => (
                        <li key={r.code}>• {r.message}</li>
                      ))}
                    </ul>
                  ) : (
                    <div className="text-sm text-muted">{t('emg.noRule')}</div>
                  )}
                </div>
                <div className="rounded-lg border border-line/60 bg-panel/60 p-3">
                  <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">{t('room.explanation')}</div>
                  <p className="text-sm leading-relaxed">{detail.explanation}</p>
                </div>
              </div>
              <div className="rounded-lg border border-crit/30 bg-crit/5 p-3">
                <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-crit">
                  <AlertOctagon size={13} /> {t('emg.guidance')}
                </div>
                <ol className="list-decimal space-y-1 pl-5 text-sm">
                  {(guidance[detail.severity] ?? guidance.INFO).map((g) => (
                    <li key={g}>{g}</li>
                  ))}
                </ol>
                <p className="mt-2 text-xs text-warn">{t('emg.noAuto')}</p>
              </div>
              {canOperate && detail.status !== 'RESOLVED' && (
                <div>
                  <label className="label" htmlFor="res-note">{t('emg.noteLabel')}</label>
                  <input id="res-note" className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('emg.notePlaceholder')} maxLength={1000} />
                </div>
              )}
              {detail.timeline && detail.timeline.length > 0 && (
                <div>
                  <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">{t('emg.timeline')}</div>
                  <ul className="space-y-1 border-l border-line pl-3 text-xs">
                    {detail.timeline.map((e) => (
                      <li key={e.id}>
                        <span className="text-muted">{fmtTime(e.timestamp)}</span> — {e.message}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

function sortIncidents(list: Incident[]) {
  const sev: Record<string, number> = { CRITICAL: 3, WARNING: 2, INFO: 1 };
  const st: Record<string, number> = { ACTIVE: 2, ACKNOWLEDGED: 1, RESOLVED: 0 };
  return [...list].sort((a, b) => st[b.status] - st[a.status] || sev[b.severity] - sev[a.severity] || b.id - a.id);
}

function SimBtn({ icon, label, onClick, busy, tone }: { icon: React.ReactNode; label: string; onClick: () => void; busy?: boolean; tone?: 'warn' }) {
  return (
    <button className={`${tone === 'warn' ? 'btn-warn' : 'btn-ghost'} h-auto min-h-[42px] justify-start text-left text-xs`} onClick={onClick} disabled={busy}>
      {icon}
      <span className="leading-tight">{label}</span>
    </button>
  );
}

function KV({ k, v, hot }: { k: string; v: string; hot?: boolean }) {
  return (
    <div className="rounded-md bg-white/[0.03] px-3 py-2">
      <div className="truncate text-[10px] uppercase tracking-wider text-muted">{k}</div>
      <div className={`truncate text-sm font-medium ${hot ? 'text-crit' : ''}`}>{v}</div>
    </div>
  );
}
