import { Brain, Database, FlaskConical, GitBranch, ShieldAlert, Sparkles } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { chartTooltip } from '../components/RoomDetail';
import { Card, Empty, LevelPill, PageHeader, RiskBar, Stat, StatusBadge } from '../components/ui';
import { useFetch } from '../hooks/useData';
import { useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { api } from '../services/api';
import type { Analysis, RoomDetail } from '../types';
import { fmtPct, fmtTime, statusColor } from '../utils/format';

interface Metrics {
  model_version: string;
  trained_at: string;
  dataset: { total_samples: number; train_samples: number; test_samples: number; class_counts: Record<string, number>; note: string };
  classifier: {
    accuracy: number; precision_macro: number; recall_macro: number; f1_macro: number; cv_accuracy_mean: number; cv_accuracy_std: number;
    per_class: Record<string, { precision: number; recall: number; f1: number; support: number }>;
    confusion_matrix: { labels: string[]; matrix: number[][] };
    feature_importances: { feature: string; importance: number }[];
    params: Record<string, unknown>;
  };
  anomaly_detector: {
    params: Record<string, unknown>;
    trained_on: number;
    metrics: { precision: number; recall: number; f1: number; roc_auc: number; flag_rate_by_class: Record<string, number>; false_positive_rate_normal: number; evaluated_as: string };
  };
}
interface AIStatus {
  available: boolean;
  model_version: string;
  trained_at: string;
  sklearn_version: string;
  window_seconds: number;
  feature_labels: Record<string, string>;
  models: { name: string; purpose: string; params: Record<string, unknown>; trained_on: number }[];
}
interface AnalysisRow {
  id: number; room_id: number; room_name: string; predicted_class: string; confidence: number; anomaly_score: number;
  is_anomaly: boolean; risk_score: number; rule_status: string; final_status: string; features: Record<string, number>; timestamp: string;
}

const CLASS_COLOR: Record<string, string> = { NORMAL: '#21C98B', WARNING: '#FFBD45', CRITICAL: '#FF4B4B', SENSOR_FAULT: '#7C8BA1' };

export default function AICenter() {
  const t = useT();
  const { data: status } = useFetch<AIStatus>('/api/ai/status');
  const { data: m } = useFetch<Metrics>('/api/ai/metrics');
  const rooms = useStore((s) => s.rooms);
  const [roomId, setRoomId] = useState<number | null>(null);
  const top = useMemo(() => [...rooms].sort((a, b) => b.risk_score - a.risk_score)[0], [rooms]);
  useEffect(() => {
    if (roomId === null && top) setRoomId(top.id);
  }, [top, roomId]);
  const labels = status?.feature_labels ?? {};

  return (
    <div className="space-y-5">
      <PageHeader
        title={t('nav.ai')}
        subtitle="Real scikit-learn models: Isolation Forest (anomaly detection) + Random Forest (risk classification), alongside an independent safety rule engine."
      />

      {/* A. status */}
      <div className="grid gap-5 lg:grid-cols-3">
        <Card title={t('ai.status')} className="lg:col-span-1">
          {status && m ? (
            <div className="space-y-4">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-ok blink" />
                <span className="text-sm font-medium text-ok">Models loaded & serving</span>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <Stat label="Model version" value={`v${status.model_version}`} />
                <Stat label="Last training" value={fmtTime(status.trained_at, true)} />
                <Stat label="Dataset size" value={m.dataset.total_samples.toLocaleString()} sub={`train ${m.dataset.train_samples} · test ${m.dataset.test_samples}`} />
                <Stat label="Window" value={`${status.window_seconds} s`} sub={`scikit-learn ${status.sklearn_version}`} />
              </div>
              <div className="rounded-lg border border-warn/30 bg-warn/5 p-3 text-xs leading-relaxed text-warn">
                <Database size={13} className="mr-1 inline" /> {m.dataset.note}
              </div>
            </div>
          ) : (
            <Empty>{t('common.loading')}</Empty>
          )}
        </Card>
        <Card title="Pipeline" className="lg:col-span-2">
          <Pipeline />
          {status && (
            <div className="mt-4 grid gap-3 md:grid-cols-2">
              {status.models.map((md) => (
                <div key={md.name} className="rounded-lg border border-line/60 bg-panel/60 p-3 text-sm">
                  <div className="flex items-center gap-2 font-semibold">
                    {md.name.startsWith('Isolation') ? <Sparkles size={15} className="text-cyan" /> : <GitBranch size={15} className="text-primary" />}
                    {md.name}
                  </div>
                  <div className="mt-0.5 text-xs text-muted">{md.purpose}</div>
                  <div className="mt-2 font-mono text-[11px] text-muted">
                    {Object.entries(md.params).map(([k, v]) => `${k}=${v}`).join(' · ')} · trained on {md.trained_on.toLocaleString()} windows
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* C + D. classification & XAI for a room */}
      <Card
        title={`${t('ai.classification')} & ${t('ai.xai')}`}
        actions={
          <select className="input w-auto py-1.5 text-xs" value={roomId ?? ''} onChange={(e) => setRoomId(Number(e.target.value))} aria-label="Room">
            {rooms.map((r) => (
              <option key={r.id} value={r.id}>
                F{r.floor_number} · {r.name} ({r.status})
              </option>
            ))}
          </select>
        }
      >
        {roomId ? <RoomAI roomId={roomId} labels={labels} /> : <Empty>{t('common.loading')}</Empty>}
      </Card>

      {/* B. anomaly detection */}
      <AnomalySection />

      {/* E. performance */}
      {m && <Performance m={m} labels={labels} />}

      <WhatIf />
    </div>
  );
}

function Pipeline() {
  const steps = [
    { t: 'Sensor window', d: '60 s of temperature + smoke readings', c: '#36D5F2' },
    { t: 'Feature engineering', d: '15 features: rates, averages, max, availability', c: '#168BFF' },
    { t: 'Isolation Forest', d: 'Anomaly score vs learned normal', c: '#36D5F2' },
    { t: 'Random Forest', d: 'P(NORMAL / WARNING / CRITICAL / FAULT)', c: '#168BFF' },
    { t: 'Safety rules', d: 'Deterministic thresholds, independent of AI', c: '#FFBD45' },
    { t: 'Final status', d: 'max(rules, AI) — AI can never cancel an alarm', c: '#FF4B4B' },
  ];
  return (
    <ol className="grid gap-2 sm:grid-cols-3 xl:grid-cols-6">
      {steps.map((s, i) => (
        <li key={s.t} className="relative rounded-lg border border-line/60 bg-panel/60 p-3">
          <div className="text-[10px] font-bold" style={{ color: s.c }}>
            STEP {i + 1}
          </div>
          <div className="mt-0.5 text-sm font-semibold">{s.t}</div>
          <div className="mt-1 text-xs leading-snug text-muted">{s.d}</div>
        </li>
      ))}
    </ol>
  );
}

function RoomAI({ roomId, labels }: { roomId: number; labels: Record<string, string> }) {
  const { data: d } = useFetch<RoomDetail>(`/api/rooms/${roomId}`, [roomId], { onTick: true });
  const a = d?.analysis;
  if (!d || !a) return <Empty>Waiting for the first analysis…</Empty>;
  const probs = ['NORMAL', 'WARNING', 'CRITICAL', 'SENSOR_FAULT'].map((k) => ({ k, v: a.probabilities[k] ?? 0 }));
  return (
    <div className="grid gap-5 lg:grid-cols-3">
      <div className="space-y-4">
        <div className="grid grid-cols-3 gap-2">
          <Box label="AI prediction"><StatusBadge status={a.ai_prediction} /><div className="mt-1 text-xs text-muted">{fmtPct(a.confidence)} confidence</div></Box>
          <Box label="Safety rules"><StatusBadge status={a.rule_status} /><div className="mt-1 text-xs text-muted">{a.rule_reasons.length} triggered</div></Box>
          <Box label="Final status"><StatusBadge status={d.status} /><div className="mt-1 text-xs text-muted">displayed</div></Box>
        </div>
        <div>
          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Class probabilities</div>
          <div className="space-y-2">
            {probs.map((p) => (
              <div key={p.k} className="text-xs">
                <div className="mb-1 flex justify-between">
                  <span>{p.k}</span>
                  <span className="font-mono">{fmtPct(p.v, 1)}</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-white/5">
                  <div className="h-full rounded-full transition-all duration-500" style={{ width: `${p.v * 100}%`, background: CLASS_COLOR[p.k] }} />
                </div>
              </div>
            ))}
          </div>
        </div>
        <div>
          <div className="mb-1 flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-muted">
            Risk score <span className="font-mono normal-case" style={{ color: statusColor(a.risk_score >= 60 ? 'CRITICAL' : a.risk_score >= 30 ? 'WARNING' : 'NORMAL') }}>{a.risk_score.toFixed(1)} / 100</span>
          </div>
          <RiskBar value={a.risk_score} />
          <ul className="mt-2 space-y-1 text-[11px] text-muted">
            {a.risk_components.map((c) => (
              <li key={c.component} className="flex justify-between gap-2">
                <span>{c.component} <span className="opacity-70">({c.detail})</span></span>
                <span className="font-mono text-ink">{c.points >= 0 ? '+' : ''}{c.points.toFixed(1)}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div>
        <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Risk factors</div>
        <div className="space-y-1.5">
          {a.factors.map((f) => (
            <div key={f.factor} className="flex items-center justify-between gap-2 rounded-md bg-white/[0.02] px-3 py-2 text-sm">
              <div className="min-w-0">
                <div>{f.factor}</div>
                <div className="truncate text-[11px] text-muted">{f.detail}</div>
              </div>
              <LevelPill level={f.level} />
            </div>
          ))}
        </div>
        <div className="mb-2 mt-4 text-xs font-semibold uppercase tracking-wider text-muted">Contributing features</div>
        <ul className="space-y-1.5">
          {a.contributions.map((c) => (
            <li key={c.feature} className="text-xs">
              <div className="mb-0.5 flex justify-between gap-2">
                <span className="truncate">{labels[c.feature] ?? c.feature}</span>
                <span className="shrink-0 font-mono text-muted">
                  {c.value} · z={c.z_score > 0 ? '+' : ''}{c.z_score}
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-white/5">
                <div className="h-full rounded-full bg-primary" style={{ width: `${c.weight * 100}%` }} />
              </div>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-[11px] text-muted">Weight = forest feature importance × deviation from typical normal windows (transparent heuristic, not SHAP).</p>
      </div>

      <div className="space-y-3">
        <div className="rounded-lg border border-line/60 bg-panel/60 p-4">
          <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
            <Brain size={13} /> Explanation
          </div>
          <p className="text-sm leading-relaxed">{a.explanation}</p>
        </div>
        {a.rule_reasons.length > 0 && (
          <div className="rounded-lg border border-warn/30 bg-warn/5 p-4">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-warn">
              <ShieldAlert size={13} /> Safety rule engine
            </div>
            <ul className="space-y-1 text-sm">
              {a.rule_reasons.map((r) => (
                <li key={r.code}>
                  <span className="font-mono text-[11px] text-muted">{r.code}</span> — {r.message}
                </li>
              ))}
            </ul>
          </div>
        )}
        <div className="rounded-lg border border-line/60 bg-panel/60 p-4 text-xs text-muted">
          <div className="mb-1 font-semibold uppercase tracking-wider">Input window</div>
          <div className="grid grid-cols-2 gap-1 font-mono">
            {Object.entries(a.features).slice(0, 10).map(([k, v]) => (
              <span key={k} className="truncate" title={labels[k]}>
                {k}: <span className="text-ink">{v}</span>
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function Box({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-line/60 bg-panel/60 p-2.5">
      <div className="mb-1.5 text-[10px] uppercase tracking-wider text-muted">{label}</div>
      {children}
    </div>
  );
}

function AnomalySection() {
  const t = useT();
  const v = useStore((s) => s.lastTick);
  const { data: anomalies } = useFetch<AnalysisRow[]>('/api/ai/analyses?anomalies_only=true&limit=40', [], { every: 5000 });
  const { data: recent } = useFetch<AnalysisRow[]>('/api/ai/analyses?limit=600', [], { every: 6000 });
  const series = useMemo(() => {
    if (!recent) return [];
    // 10-second buckets: highest anomaly score of any room + number of flagged analyses
    const byT = new Map<number, { t: string; max: number; flagged: number }>();
    for (const r of [...recent].reverse()) {
      const k = Math.floor(new Date(r.timestamp).getTime() / 10000);
      const e = byT.get(k) ?? { t: fmtTime(new Date(k * 10000).toISOString()), max: 0, flagged: 0 };
      e.max = Math.max(e.max, r.anomaly_score);
      e.flagged += r.is_anomaly ? 1 : 0;
      byT.set(k, e);
    }
    return [...byT.values()].map((e) => ({ t: e.t, max: +e.max.toFixed(3), flagged: e.flagged }));
  }, [recent]);
  void v;
  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
      <Card title={`${t('ai.anomaly')} — score history (all rooms)`}>
        <div style={{ height: 230 }}>
          {series.length > 1 ? (
            <ResponsiveContainer>
              <LineChart data={series} margin={{ top: 4, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="t" tick={{ fill: '#94A7BC', fontSize: 10 }} minTickGap={50} />
                <YAxis yAxisId="s" domain={[0, 1]} tick={{ fill: '#94A7BC', fontSize: 10 }} />
                <YAxis yAxisId="n" orientation="right" allowDecimals={false} tick={{ fill: '#94A7BC', fontSize: 10 }} width={28} />
                <Tooltip {...chartTooltip} />
                <Line yAxisId="s" type="monotone" dataKey="max" name="Highest anomaly score (any room)" stroke="#FF8A3D" dot={false} strokeWidth={2} isAnimationActive={false} />
                <Line yAxisId="n" type="stepAfter" dataKey="flagged" name="Flagged analyses" stroke="#36D5F2" dot={false} strokeWidth={1.2} strokeDasharray="4 3" isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <Empty>Collecting analysis history…</Empty>
          )}
        </div>
        <p className="mt-2 text-xs text-muted">An anomaly means “unusual pattern”, not proof of fire. Scores are calibrated 0–1 against the training distribution.</p>
      </Card>
      <Card title="Recent anomaly events" bodyClass="max-h-[300px] overflow-y-auto">
        {anomalies && anomalies.length ? (
          <table className="table-base">
            <thead>
              <tr>
                <th>{t('common.time')}</th>
                <th>{t('common.room')}</th>
                <th>Score</th>
                <th>°C</th>
                <th>Smoke</th>
              </tr>
            </thead>
            <tbody>
              {anomalies.map((r) => (
                <tr key={r.id}>
                  <td className="text-xs">{fmtTime(r.timestamp)}</td>
                  <td className="text-xs">{r.room_name}</td>
                  <td className="font-mono text-xs text-[#FF8A3D]">{r.anomaly_score.toFixed(2)}</td>
                  <td className="font-mono text-xs">{r.features.temp_current?.toFixed(1)}</td>
                  <td className="font-mono text-xs">{r.features.smoke_current?.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <Empty>No anomalies recorded yet. Start the demo to see the detector in action.</Empty>
        )}
      </Card>
    </div>
  );
}

function Performance({ m, labels }: { m: Metrics; labels: Record<string, string> }) {
  const t = useT();
  const c = m.classifier;
  const bars = [
    { name: 'Accuracy', v: c.accuracy },
    { name: 'Precision', v: c.precision_macro },
    { name: 'Recall', v: c.recall_macro },
    { name: 'F1-score', v: c.f1_macro },
  ];
  const cm = c.confusion_matrix;
  const maxCell = Math.max(...cm.matrix.flat());
  const fi = c.feature_importances.slice(0, 10).map((f) => ({ name: labels[f.feature] ?? f.feature, v: +(f.importance * 100).toFixed(2) }));
  const an = m.anomaly_detector.metrics;
  const flag = Object.entries(an.flag_rate_by_class).map(([k, v]) => ({ k, v: +(v * 100).toFixed(1) }));
  return (
    <>
      <div className="grid gap-5 lg:grid-cols-3">
        <Card title={`${t('ai.performance')} — Random Forest`}>
          <div style={{ height: 200 }}>
            <ResponsiveContainer>
              <BarChart data={bars} margin={{ top: 8, right: 4, left: -18, bottom: 0 }}>
                <CartesianGrid stroke="#22364F" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fill: '#94A7BC', fontSize: 11 }} />
                <YAxis domain={[0.8, 1]} tick={{ fill: '#94A7BC', fontSize: 10 }} tickFormatter={(v) => `${(v * 100).toFixed(0)}%`} />
                <Tooltip {...chartTooltip} formatter={(v: number) => `${(v * 100).toFixed(2)}%`} />
                <Bar dataKey="v" radius={[4, 4, 0, 0]} fill="#168BFF" />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="mt-2 text-xs text-muted">
            Macro-averaged on the held-out test split ({m.dataset.test_samples} windows). 5-fold CV accuracy {fmtPct(c.cv_accuracy_mean, 2)} ± {fmtPct(c.cv_accuracy_std, 2)}.
          </p>
        </Card>
        <Card title="Confusion matrix (test split)">
          <div className="overflow-x-auto">
            <table className="w-full text-center text-xs" data-testid="confusion-matrix">
              <thead>
                <tr>
                  <th className="p-1 text-left text-[10px] text-muted">true ↓ / pred →</th>
                  {cm.labels.map((l) => (
                    <th key={l} className="p-1 text-[10px] font-semibold text-muted">{l.replace('SENSOR_', '')}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {cm.matrix.map((row, i) => (
                  <tr key={cm.labels[i]}>
                    <td className="p-1 text-left text-[10px] font-semibold text-muted">{cm.labels[i].replace('SENSOR_', '')}</td>
                    {row.map((v, j) => (
                      <td key={j} className="p-0.5">
                        <div className="rounded py-2.5 font-mono" style={{ background: i === j ? `rgba(22,139,255,${0.15 + (0.75 * v) / maxCell})` : v ? `rgba(255,75,75,${0.15 + Math.min(0.6, v / 20)})` : 'rgba(255,255,255,0.03)' }}>
                          {v}
                        </div>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <table className="mt-3 w-full text-[11px]">
            <thead className="text-muted">
              <tr>
                <th className="text-left font-medium">Class</th>
                <th className="font-medium">Precision</th>
                <th className="font-medium">Recall</th>
                <th className="font-medium">F1</th>
                <th className="font-medium">n</th>
              </tr>
            </thead>
            <tbody className="font-mono">
              {Object.entries(c.per_class).map(([k, v]) => (
                <tr key={k} className="text-center">
                  <td className="text-left font-sans">{k}</td>
                  <td>{(v.precision * 100).toFixed(1)}</td>
                  <td>{(v.recall * 100).toFixed(1)}</td>
                  <td>{(v.f1 * 100).toFixed(1)}</td>
                  <td>{v.support}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        <Card title="Isolation Forest evaluation">
          <div className="grid grid-cols-3 gap-3">
            <Stat label="Precision" value={fmtPct(an.precision, 1)} />
            <Stat label="Recall" value={fmtPct(an.recall, 1)} />
            <Stat label="ROC AUC" value={an.roc_auc.toFixed(3)} />
          </div>
          <div className="mt-3 text-xs text-muted">Share of test windows flagged as anomalous, by true class:</div>
          <div style={{ height: 130 }}>
            <ResponsiveContainer>
              <BarChart data={flag} layout="vertical" margin={{ top: 6, right: 30, left: 20, bottom: 0 }}>
                <XAxis type="number" domain={[0, 100]} hide />
                <YAxis type="category" dataKey="k" tick={{ fill: '#94A7BC', fontSize: 10 }} width={86} />
                <Tooltip {...chartTooltip} formatter={(v: number) => `${v}%`} />
                <Bar dataKey="v" radius={[0, 4, 4, 0]} label={{ position: 'right', fill: '#94A7BC', fontSize: 10, formatter: (v: number) => `${v}%` }}>
                  {flag.map((f) => (
                    <Cell key={f.k} fill={CLASS_COLOR[f.k]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="text-[11px] text-muted">Trained on NORMAL windows only (novelty detection). Mild warnings are intentionally not all “anomalous” — the classifier and the rules cover them.</p>
        </Card>
      </div>
      <Card title="Feature importance (Random Forest, Gini)">
        <div style={{ height: 260 }}>
          <ResponsiveContainer>
            <BarChart data={fi} layout="vertical" margin={{ top: 4, right: 40, left: 40, bottom: 0 }}>
              <XAxis type="number" tick={{ fill: '#94A7BC', fontSize: 10 }} unit="%" />
              <YAxis type="category" dataKey="name" tick={{ fill: '#94A7BC', fontSize: 11 }} width={190} />
              <Tooltip {...chartTooltip} formatter={(v: number) => `${v}%`} />
              <Bar dataKey="v" fill="#36D5F2" radius={[0, 4, 4, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>
    </>
  );
}

function WhatIf() {
  const [p, setP] = useState({ t0: 24, t1: 30, s0: 0.03, s1: 0.03, seconds: 60 });
  const [res, setRes] = useState<Analysis | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setErr(null);
    const n = 30;
    const window = Array.from({ length: n }, (_, i) => {
      const f = i / (n - 1);
      return { t: f * p.seconds, temperature: +(p.t0 + (p.t1 - p.t0) * f + (Math.random() - 0.5) * 0.2).toFixed(2), smoke: +Math.max(0, p.s0 + (p.s1 - p.s0) * f).toFixed(4) };
    });
    try {
      setRes(await api<Analysis>('/api/ai/analyze', { method: 'POST', json: { window } }));
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const field = (k: keyof typeof p, label: string, step: number, min: number, max: number) => (
    <label className="block text-xs">
      <span className="label">{label}: <b className="font-mono text-ink">{p[k]}</b></span>
      <input type="range" min={min} max={max} step={step} value={p[k]} onChange={(e) => setP({ ...p, [k]: Number(e.target.value) })} className="w-full accent-[#168BFF]" />
    </label>
  );
  return (
    <Card title={<span className="flex items-center gap-2"><FlaskConical size={14} /> What-if analysis (live model, nothing stored)</span>}>
      <div className="grid gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
        <div className="space-y-3">
          {field('t0', 'Start temperature °C', 0.5, 15, 80)}
          {field('t1', 'End temperature °C', 0.5, 15, 130)}
          {field('s0', 'Start smoke index', 0.01, 0, 1)}
          {field('s1', 'End smoke index', 0.01, 0, 1)}
          {field('seconds', 'Window length s', 5, 10, 60)}
          <button className="btn-primary w-full" onClick={run}>Analyze window</button>
          {err && <div className="text-xs text-crit">{err}</div>}
        </div>
        {res ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span className="text-muted">AI:</span> <StatusBadge status={res.ai_prediction} /> <span className="text-xs text-muted">{fmtPct(res.confidence)}</span>
              <span className="text-muted">Anomaly:</span> <span className="font-mono">{res.anomaly_score.toFixed(2)}{res.is_anomaly ? ' (flagged)' : ''}</span>
              <span className="text-muted">Rules:</span> <StatusBadge status={res.rule_status} />
              <span className="text-muted">Final:</span> <StatusBadge status={res.final_status} />
            </div>
            <RiskBar value={res.risk_score} />
            <p className="text-sm leading-relaxed">{res.explanation}</p>
          </div>
        ) : (
          <Empty>Set a scenario and click “Analyze window” to query the trained models directly.</Empty>
        )}
      </div>
    </Card>
  );
}
