import { Download, RefreshCw } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { chartTooltip } from '../components/RoomDetail';
import { Card, Empty, PageHeader, Stat } from '../components/ui';
import { useFetch } from '../hooks/useData';
import { useT } from '../i18n';
import { download } from '../services/api';
import { fmtDuration, fmtPct, fmtTime } from '../utils/format';

interface Overview {
  range: { start: string; end: string; bucket: string };
  temperature_trend: Record<string, number | string>[];
  smoke_trend: Record<string, number | string>[];
  risk_history: { t: string; avg: number; max: number }[];
  anomaly_frequency: { t: string; anomalies: number }[];
  alerts_by_severity: { severity: string; count: number }[];
  incidents_by_floor: { floor: string; CRITICAL: number; WARNING: number; INFO: number }[];
  incidents_by_type: { event_type: string; count: number }[];
  sensor_availability: { state: string; count: number }[];
  summary: {
    total_readings: number; total_analyses: number; total_incidents: number; critical_incidents: number; anomalies_detected: number;
    mean_time_to_acknowledge_s: number | null; mean_time_to_resolve_s: number | null; sensor_online_ratio: number | null;
    data_completeness: number | null; avg_risk: number | null;
  };
}

const PRESETS = [
  { k: '30m', label: '30 min', ms: 30 * 60e3 },
  { k: '3h', label: '3 h', ms: 3 * 3600e3 },
  { k: '24h', label: '24 h', ms: 24 * 3600e3 },
  { k: '7d', label: '7 days', ms: 7 * 86400e3 },
];
const FLOOR_COLORS = ['#36D5F2', '#168BFF', '#A78BFA', '#21C98B', '#FFBD45', '#FF8A3D', '#F472B6', '#94A7BC'];
const SEV_COLORS: Record<string, string> = { CRITICAL: '#FF4B4B', WARNING: '#FFBD45', INFO: '#36D5F2' };
const AV_COLORS: Record<string, string> = { online: '#21C98B', offline: '#FF4B4B', maintenance: '#FFBD45', disabled: '#7C8BA1', faulty: '#FF8A3D' };

const toLocalInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

export default function Analytics() {
  const t = useT();
  const [preset, setPreset] = useState('3h');
  const [custom, setCustom] = useState<{ from: string; to: string }>({ from: '', to: '' });
  const [nonce, setNonce] = useState(0);
  const range = useMemo(() => {
    if (preset === 'custom' && custom.from && custom.to) return { start: new Date(custom.from).toISOString(), end: new Date(custom.to).toISOString() };
    const p = PRESETS.find((x) => x.k === preset) ?? PRESETS[1];
    const end = new Date();
    return { start: new Date(end.getTime() - p.ms).toISOString(), end: end.toISOString() };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preset, custom, nonce]);
  const qs = `start=${encodeURIComponent(range.start)}&end=${encodeURIComponent(range.end)}`;
  useEffect(() => {
    if (preset === 'custom') return;
    const id = window.setInterval(() => setNonce((n) => n + 1), 15000); // slide the window forward
    return () => window.clearInterval(id);
  }, [preset]);
  const { data, loading, error } = useFetch<Overview>(`/api/analytics/overview?${qs}`);
  const s = data?.summary;
  const fmtT = (v: string) => fmtTime(v, preset === '24h' || preset === '7d' || preset === 'custom');

  return (
    <div className="space-y-5">
      <PageHeader
        title={t('analytics.title')}
        subtitle={t('an.subtitle')}
        actions={
          <>
            <div className="flex rounded-lg border border-line bg-panel/70 p-0.5">
              {PRESETS.map((p) => (
                <button key={p.k} onClick={() => setPreset(p.k)} className={`rounded-md px-3 py-1.5 text-xs ${preset === p.k ? 'bg-primary text-white' : 'text-muted hover:text-ink'}`}>
                  {t(`an.p.${p.k}`)}
                </button>
              ))}
            </div>
            <input type="datetime-local" className="input w-auto py-1.5 text-xs" aria-label={t('common.from')} value={custom.from} onChange={(e) => { setCustom({ ...custom, from: e.target.value }); setPreset('custom'); }} max={toLocalInput(new Date())} />
            <input type="datetime-local" className="input w-auto py-1.5 text-xs" aria-label={t('common.to')} value={custom.to} onChange={(e) => { setCustom({ ...custom, to: e.target.value }); setPreset('custom'); }} />
            <button className="btn-ghost text-xs" onClick={() => setNonce((n) => n + 1)} aria-label={t('an.refresh')}>
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            </button>
            <div className="flex gap-1">
              {(['readings', 'analyses', 'incidents'] as const).map((k) => (
                <button key={k} className="btn-ghost text-xs" onClick={() => download(`/api/analytics/export?kind=${k}&${qs}`, `fireguard360_${k}.csv`)}>
                  <Download size={13} /> {t(`an.export.${k}`)}
                </button>
              ))}
            </div>
          </>
        }
      />
      {error && <div className="rounded-md bg-crit/10 px-3 py-2 text-sm text-crit">{error}</div>}

      <Card title={t('an.summary')}>
        {s ? (
          <div className="grid grid-cols-2 gap-5 md:grid-cols-5">
            <Stat label={t('an.readings')} value={s.total_readings.toLocaleString()} sub={t('an.bucket', { b: data?.range.bucket ?? '' })} />
            <Stat label={t('an.analyses')} value={s.total_analyses.toLocaleString()} sub={t('an.avgRisk', { v: s.avg_risk ?? '—' })} />
            <Stat label={t('an.incidents')} value={s.total_incidents} sub={t('an.critical', { n: s.critical_incidents })} color={s.critical_incidents ? '#FF4B4B' : undefined} />
            <Stat label={t('an.anomalies')} value={s.anomalies_detected} sub="Isolation Forest" />
            <Stat label={t('an.online')} value={fmtPct(s.sensor_online_ratio)} sub={t('an.completeness', { v: fmtPct(s.data_completeness) })} />
            <Stat label={t('an.mtta')} value={fmtDuration(s.mean_time_to_acknowledge_s)} sub={t('an.operatorOnly')} />
            <Stat label={t('an.mttr')} value={fmtDuration(s.mean_time_to_resolve_s)} sub={t('an.operatorOnly')} />
          </div>
        ) : (
          <Empty>{t('common.loading')}</Empty>
        )}
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <ChartCard title={t('an.tempTrend')} empty={!data?.temperature_trend.length}>
          <LineChart data={data?.temperature_trend} margin={{ top: 4, right: 8, left: -14, bottom: 0 }}>
            <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="t" tickFormatter={fmtT} tick={{ fill: '#94A7BC', fontSize: 10 }} minTickGap={50} />
            <YAxis tick={{ fill: '#94A7BC', fontSize: 10 }} domain={['auto', 'auto']} />
            <Tooltip {...chartTooltip} labelFormatter={(v) => fmtTime(String(v), true)} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {floorKeys(data?.temperature_trend).map((f, i) => (
              <Line key={f} dataKey={`floor${f}`} name={`${t('common.floor')} ${f}`} stroke={FLOOR_COLORS[i % FLOOR_COLORS.length]} dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
            ))}
          </LineChart>
        </ChartCard>
        <ChartCard title={t('an.smokeTrend')} empty={!data?.smoke_trend.length}>
          <LineChart data={data?.smoke_trend} margin={{ top: 4, right: 8, left: -14, bottom: 0 }}>
            <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="t" tickFormatter={fmtT} tick={{ fill: '#94A7BC', fontSize: 10 }} minTickGap={50} />
            <YAxis tick={{ fill: '#94A7BC', fontSize: 10 }} />
            <Tooltip {...chartTooltip} labelFormatter={(v) => fmtTime(String(v), true)} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {floorKeys(data?.smoke_trend).map((f, i) => (
              <Line key={f} dataKey={`floor${f}`} name={`${t('common.floor')} ${f}`} stroke={FLOOR_COLORS[i % FLOOR_COLORS.length]} dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
            ))}
          </LineChart>
        </ChartCard>
        <ChartCard title={t('an.riskHistory')} empty={!data?.risk_history.length}>
          <AreaChart data={data?.risk_history} margin={{ top: 4, right: 8, left: -14, bottom: 0 }}>
            <defs>
              <linearGradient id="rmax" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#FF4B4B" stopOpacity={0.45} />
                <stop offset="100%" stopColor="#FF4B4B" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="t" tickFormatter={fmtT} tick={{ fill: '#94A7BC', fontSize: 10 }} minTickGap={50} />
            <YAxis domain={[0, 100]} tick={{ fill: '#94A7BC', fontSize: 10 }} />
            <Tooltip {...chartTooltip} labelFormatter={(v) => fmtTime(String(v), true)} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Area dataKey="max" name={t('an.maxRisk')} stroke="#FF4B4B" fill="url(#rmax)" isAnimationActive={false} />
            <Area dataKey="avg" name={t('an.avgRiskLine')} stroke="#36D5F2" fill="transparent" isAnimationActive={false} />
          </AreaChart>
        </ChartCard>
        <ChartCard title={t('an.anomalyFreq')} empty={!data?.anomaly_frequency.length}>
          <BarChart data={data?.anomaly_frequency} margin={{ top: 4, right: 8, left: -14, bottom: 0 }}>
            <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="t" tickFormatter={fmtT} tick={{ fill: '#94A7BC', fontSize: 10 }} minTickGap={50} />
            <YAxis allowDecimals={false} tick={{ fill: '#94A7BC', fontSize: 10 }} />
            <Tooltip {...chartTooltip} labelFormatter={(v) => fmtTime(String(v), true)} />
            <Bar dataKey="anomalies" name={t('an.anomaliesBar')} fill="#FF8A3D" radius={[3, 3, 0, 0]} />
          </BarChart>
        </ChartCard>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <ChartCard title={t('an.bySeverity')} height={220} empty={!data || !data.alerts_by_severity.some((a) => a.count)}>
          <PieChart>
            <Pie data={data?.alerts_by_severity} dataKey="count" nameKey="severity" innerRadius={50} outerRadius={80} paddingAngle={2} stroke="none">
              {data?.alerts_by_severity.map((a) => <Cell key={a.severity} fill={SEV_COLORS[a.severity]} />)}
            </Pie>
            <Tooltip {...chartTooltip} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
          </PieChart>
        </ChartCard>
        <ChartCard title={t('an.byFloor')} height={220} empty={!data?.incidents_by_floor.length}>
          <BarChart data={data?.incidents_by_floor} margin={{ top: 4, right: 8, left: -18, bottom: 0 }}>
            <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="floor" tick={{ fill: '#94A7BC', fontSize: 11 }} />
            <YAxis allowDecimals={false} tick={{ fill: '#94A7BC', fontSize: 10 }} />
            <Tooltip {...chartTooltip} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {(['CRITICAL', 'WARNING', 'INFO'] as const).map((k) => (
              <Bar key={k} dataKey={k} stackId="a" fill={SEV_COLORS[k]} />
            ))}
          </BarChart>
        </ChartCard>
        <ChartCard title={t('an.availability')} height={220} empty={!data}>
          <BarChart data={data?.sensor_availability} layout="vertical" margin={{ top: 4, right: 24, left: 10, bottom: 0 }}>
            <XAxis type="number" allowDecimals={false} tick={{ fill: '#94A7BC', fontSize: 10 }} />
            <YAxis type="category" dataKey="state" tick={{ fill: '#94A7BC', fontSize: 11 }} width={80} />
            <Tooltip {...chartTooltip} />
            <Bar dataKey="count" radius={[0, 3, 3, 0]}>
              {data?.sensor_availability.map((a) => <Cell key={a.state} fill={AV_COLORS[a.state] ?? '#94A7BC'} />)}
            </Bar>
          </BarChart>
        </ChartCard>
      </div>
    </div>
  );
}

function floorKeys(rows?: Record<string, unknown>[] | null): number[] {
  const s = new Set<number>();
  (rows ?? []).forEach((r) => Object.keys(r).forEach((k) => { const m = /^floor(-?\d+)$/.exec(k); if (m) s.add(Number(m[1])); }));
  return [...s].sort((a, b) => a - b);
}

function ChartCard({ title, children, empty, height = 260 }: { title: string; children: React.ReactElement; empty?: boolean; height?: number }) {
  const t = useT();
  return (
    <Card title={title}>
      <div style={{ height }}>{empty ? <Empty>{t('an.noData')}</Empty> : <ResponsiveContainer>{children}</ResponsiveContainer>}</div>
    </Card>
  );
}
