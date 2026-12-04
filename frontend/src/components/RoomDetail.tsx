import { Activity, Brain, Cpu, Flame, ShieldAlert, Thermometer, Wind } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useFetch } from '../hooks/useData';
import { useT } from '../i18n';
import type { RoomDetail as RD } from '../types';
import { fmtPct, fmtSmoke, fmtTemp, fmtTime, statusColor, timeAgo } from '../utils/format';
import { LevelPill, RiskBar, SimTag, Stat, StatusBadge } from './ui';

export const chartTooltip = {
  contentStyle: { background: '#101E30', border: '1px solid #22364F', borderRadius: 8, fontSize: 12 },
  labelStyle: { color: '#94A7BC' },
};

export default function RoomDetail({ roomId, compact = false }: { roomId: number; compact?: boolean }) {
  const t = useT();
  const { data: d, error } = useFetch<RD>(`/api/rooms/${roomId}`, [roomId], { onTick: true });
  if (error && !d) return <div className="text-sm text-crit">{error}</div>;
  if (!d) return <div className="text-sm text-muted">{t('common.loading')}</div>;
  const a = d.analysis;
  const hist = d.history.map((h) => ({ ...h, label: fmtTime(h.t) }));
  const crit = d.status === 'CRITICAL';

  return (
    <div className="space-y-4" data-testid="room-detail">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-xs text-muted">
            {d.building_name} · {t('common.floor')} {d.floor_number} · {d.code}
          </div>
          <div className="mt-0.5 flex items-center gap-2 text-lg font-semibold">
            {crit && <Flame size={18} className="text-crit" />}
            {d.name}
          </div>
        </div>
        <StatusBadge status={d.status} size="lg" />
      </div>

      <div className="grid grid-cols-2 gap-3">
        <Metric icon={<Thermometer size={15} />} label={t('room.temperature')} value={fmtTemp(d.temperature)} color={crit ? '#FF4B4B' : undefined} />
        <Metric icon={<Wind size={15} />} label={t('room.smoke')} value={fmtSmoke(d.smoke)} sub={t('room.smokeNote')} />
        <Metric icon={<Brain size={15} />} label={t('room.risk')} value={(d.risk_score ?? 0).toFixed(0)} color={statusColor(d.risk_score >= 60 ? 'CRITICAL' : d.risk_score >= 30 ? 'WARNING' : 'NORMAL')} sub="0–100" />
        <Metric icon={<Activity size={15} />} label={t('room.lastUpdate')} value={timeAgo(d.last_update)} sub={fmtTime(d.last_update)} />
      </div>

      {d.scenario !== 'normal' && (
        <div className="flex items-center justify-between rounded-lg border border-cyan/30 bg-cyan/5 px-3 py-2 text-xs">
          <span>
            {t('room.scenario')}: <b className="text-cyan">{d.scenario_label}</b>
          </span>
          <SimTag />
        </div>
      )}

      <div className="rounded-lg border border-line/60 bg-panel/60 p-3">
        <div className="mb-2 flex items-center justify-between text-xs text-muted">
          <span>{t('room.recent')}</span>
          <span className="flex gap-3">
            <span className="flex items-center gap-1"><i className="inline-block h-2 w-2 rounded-full bg-[#FF8A3D]" />°C</span>
            <span className="flex items-center gap-1"><i className="inline-block h-2 w-2 rounded-full bg-cyan" />smoke ×100</span>
          </span>
        </div>
        <div style={{ height: compact ? 120 : 150 }}>
          {hist.length > 1 ? (
            <ResponsiveContainer>
              <LineChart data={hist.map((h) => ({ ...h, smoke100: h.smoke != null ? h.smoke * 100 : null }))} margin={{ top: 4, right: 4, left: -22, bottom: 0 }}>
                <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: '#94A7BC', fontSize: 10 }} minTickGap={40} />
                <YAxis tick={{ fill: '#94A7BC', fontSize: 10 }} domain={['auto', 'auto']} />
                <Tooltip {...chartTooltip} />
                <Line type="monotone" dataKey="temperature" name="Temp °C" stroke="#FF8A3D" dot={false} strokeWidth={2} isAnimationActive={false} />
                <Line type="monotone" dataKey="smoke100" name="Smoke ×100" stroke="#36D5F2" dot={false} strokeWidth={1.6} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <div className="flex h-full items-center justify-center text-xs text-muted">{t('common.loading')}</div>
          )}
        </div>
      </div>

      <div>
        <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">{t('room.sensors')}</div>
        <div className="space-y-1.5">
          {d.sensors.map((s) => {
            const ok = s.enabled && s.status === 'online' && !s.fault;
            return (
              <div key={s.id} className="flex items-center justify-between rounded-md bg-white/[0.02] px-3 py-2 text-sm">
                <span className="flex items-center gap-2">
                  <span className={`h-2 w-2 rounded-full ${ok ? 'bg-ok' : 'bg-fault blink'}`} />
                  <span className="font-mono text-xs">{s.code}</span>
                  <span className="text-xs text-muted">{s.sensor_type}</span>
                </span>
                <span className="flex items-center gap-3 text-xs">
                  <span className="font-mono">{s.sensor_type === 'temperature' ? fmtTemp(s.last_value) : fmtSmoke(s.last_value)}</span>
                  <span className={ok ? 'text-ok' : 'text-warn'}>{!s.enabled ? 'disabled' : s.fault ? 'malfunction' : s.status}</span>
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {a && (
        <div className="space-y-3">
          <div className="grid grid-cols-3 gap-2">
            <Verdict icon={<Brain size={14} />} label={t('room.ai')} status={a.ai_prediction} sub={fmtPct(a.confidence)} />
            <Verdict icon={<ShieldAlert size={14} />} label={t('room.rule')} status={a.rule_status} sub={`${a.rule_reasons.length} rule(s)`} />
            <Verdict icon={<Cpu size={14} />} label={t('room.final')} status={d.status} sub={a.is_anomaly ? 'anomaly' : 'no anomaly'} />
          </div>
          {!compact && (
            <div className="grid grid-cols-2 gap-1.5">
              {a.factors.map((f) => (
                <div key={f.factor} className="flex items-center justify-between rounded-md bg-white/[0.02] px-2.5 py-1.5 text-xs" title={f.detail}>
                  <span className="text-muted">{f.factor}</span>
                  <LevelPill level={f.level} />
                </div>
              ))}
            </div>
          )}
          <div className="rounded-lg border border-line/60 bg-panel/60 p-3">
            <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">{t('room.explanation')}</div>
            <p className="text-sm leading-relaxed text-ink/90">{a.explanation}</p>
          </div>
          {d.status !== 'NORMAL' && (
            <div className="rounded-lg border p-3" style={{ borderColor: `${statusColor(d.status)}55`, background: `${statusColor(d.status)}0d` }}>
              <div className="mb-1 text-xs font-semibold uppercase tracking-wider" style={{ color: statusColor(d.status) }}>
                {t('room.recommended')}
              </div>
              <p className="text-sm leading-relaxed">{a.recommended_action}</p>
            </div>
          )}
          {!compact && hist.length > 1 && (
            <div className="rounded-lg border border-line/60 bg-panel/60 p-3">
              <div className="mb-1 text-xs text-muted">{t('room.risk')}</div>
              <div style={{ height: 80 }}>
                <ResponsiveContainer>
                  <AreaChart data={hist} margin={{ top: 4, right: 4, left: -28, bottom: 0 }}>
                    <defs>
                      <linearGradient id="riskFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#FF4B4B" stopOpacity={0.5} />
                        <stop offset="100%" stopColor="#FF4B4B" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <YAxis domain={[0, 100]} tick={{ fill: '#94A7BC', fontSize: 9 }} ticks={[0, 30, 60, 100]} />
                    <XAxis dataKey="label" hide />
                    <Tooltip {...chartTooltip} />
                    <Area type="monotone" dataKey="risk" stroke="#FF4B4B" fill="url(#riskFill)" isAnimationActive={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
          <div className="pt-1">
            <RiskBar value={d.risk_score ?? 0} />
          </div>
        </div>
      )}
    </div>
  );
}

function Metric({ icon, label, value, sub, color }: { icon: React.ReactNode; label: string; value: string; sub?: string; color?: string }) {
  return (
    <div className="rounded-lg border border-line/60 bg-panel/60 p-3">
      <div className="flex items-center gap-1.5 text-muted">
        {icon}
        <span className="truncate text-[11px] uppercase tracking-wider">{label}</span>
      </div>
      <Stat label="" value={value} sub={sub} color={color} />
    </div>
  );
}

function Verdict({ icon, label, status, sub }: { icon: React.ReactNode; label: string; status: string; sub: string }) {
  return (
    <div className="rounded-lg border border-line/60 bg-panel/60 p-2.5">
      <div className="mb-1.5 flex items-center gap-1 text-[10px] uppercase tracking-wider text-muted">
        {icon}
        {label}
      </div>
      <StatusBadge status={status} />
      <div className="mt-1 text-[11px] text-muted">{sub}</div>
    </div>
  );
}
