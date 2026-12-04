import { AlertOctagon, AlertTriangle, Building2, CheckCircle2, Cpu, Layers, ShieldAlert, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import BuildingPanel from '../components/building/BuildingPanel';
import DemoProgress from '../components/DemoProgress';
import RoomDetail from '../components/RoomDetail';
import { ActivityFeed } from '../layouts/Shell';
import { Card, Drawer, RiskBar, StatusBadge } from '../components/ui';
import { useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { statusColor } from '../utils/format';

export default function Overview() {
  const t = useT();
  const summary = useStore((s) => s.summary);
  const rooms = useStore((s) => s.rooms);
  const [room, setRoom] = useState<number | null>(null);
  const sys = summary?.system_status ?? 'NORMAL';

  const cards = [
    { k: 'card.buildings', v: summary?.total_buildings, icon: Building2, c: '#168BFF' },
    { k: 'card.floors', v: summary?.total_floors, icon: Layers, c: '#36D5F2' },
    { k: 'card.active', v: summary ? `${summary.active_sensors}/${summary.total_sensors}` : undefined, icon: Cpu, c: '#36D5F2' },
    { k: 'card.normal', v: summary?.normal_sensors, icon: CheckCircle2, c: '#21C98B' },
    { k: 'card.warning', v: summary?.warning_sensors, icon: AlertTriangle, c: '#FFBD45' },
    { k: 'card.critical', v: summary?.critical_alerts, icon: AlertOctagon, c: '#FF4B4B' },
  ];
  const risky = [...rooms].sort((a, b) => (b.risk_score ?? 0) - (a.risk_score ?? 0)).slice(0, 4);

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {cards.map((c) => (
          <div key={c.k} className="card p-4" data-testid={`summary-${c.k}`}>
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium uppercase tracking-wider text-muted">{t(c.k)}</span>
              <span className="grid h-7 w-7 place-items-center rounded-lg" style={{ background: `${c.c}18`, color: c.c }}>
                <c.icon size={15} />
              </span>
            </div>
            <div className="kpi mt-2 text-[26px]" style={c.k === 'card.critical' && Number(c.v) > 0 ? { color: '#FF4B4B' } : undefined}>
              {c.v ?? '—'}
            </div>
          </div>
        ))}
      </div>

      <DemoProgress />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card title={t('overview.building')} actions={<span className="text-xs text-muted">{summary?.building_name}</span>}>
          <BuildingPanel selectedRoomId={room} onSelectRoom={setRoom} />
          <p className="mt-2 text-center text-xs text-muted">{t('building.clickRoom')}</p>
        </Card>

        <div className="space-y-5">
          <SafetyStatus sys={sys} />
          <Card title={t('overview.highestRisk')} bodyClass="px-5 py-3">
            <ul className="space-y-2.5">
              {risky.map((r) => (
                <li key={r.id}>
                  <button className="w-full text-left" onClick={() => setRoom(r.id)}>
                    <div className="mb-1 flex items-center justify-between text-sm">
                      <span className="truncate">
                        {r.name} <span className="text-xs text-muted">· F{r.floor_number}</span>
                      </span>
                      <StatusBadge status={r.status} />
                    </div>
                    <RiskBar value={r.risk_score ?? 0} />
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          <Card title={t('overview.activity')} bodyClass="max-h-[420px] overflow-y-auto px-3 py-2" actions={<Link to="/incidents" className="text-xs text-primary hover:underline">{t('ov.history')}</Link>}>
            <ActivityFeed limit={18} compact />
          </Card>
        </div>
      </div>

      <Drawer open={room !== null} onClose={() => setRoom(null)} title={t('ov.roomDetails')}>
        {room !== null && <RoomDetail roomId={room} />}
      </Drawer>
    </div>
  );
}

function SafetyStatus({ sys }: { sys: 'NORMAL' | 'WARNING' | 'EMERGENCY' }) {
  const t = useT();
  const summary = useStore((s) => s.summary);
  const c = statusColor(sys);
  const Icon = sys === 'EMERGENCY' ? ShieldAlert : sys === 'WARNING' ? AlertTriangle : ShieldCheck;
  const rb = summary?.rooms_by_status;
  return (
    <section className={`card overflow-hidden ${sys === 'EMERGENCY' ? 'shadow-glowc' : ''}`} data-testid="safety-status">
      <div className="card-header">
        <h2 className="card-title">{t('overview.safety')}</h2>
      </div>
      <div className="relative p-5">
        <div className="absolute inset-0 opacity-[0.08]" style={{ background: `radial-gradient(400px 160px at 20% 30%, ${c}, transparent)` }} />
        <div className="relative flex items-center gap-4">
          <div className={`grid h-16 w-16 shrink-0 place-items-center rounded-2xl ${sys === 'EMERGENCY' ? 'pulse-critical' : ''}`} style={{ background: `${c}1f`, color: c, boxShadow: `inset 0 0 0 1px ${c}66` }}>
            <Icon size={32} />
          </div>
          <div className="min-w-0">
            <div className="text-[28px] font-bold leading-none tracking-tight" style={{ color: c }} data-testid="system-status">
              {sys}
            </div>
            <div className="mt-1 text-sm font-medium">{t(`sys.${sys}`)}</div>
          </div>
        </div>
        <p className="relative mt-3 text-[13px] leading-relaxed text-muted">{t(`sys.${sys}.desc`)}</p>
        {rb && (
          <div className="relative mt-4 grid grid-cols-4 gap-2 text-center">
            {(['NORMAL', 'WARNING', 'CRITICAL', 'SENSOR_FAULT'] as const).map((k) => (
              <div key={k} className="rounded-lg bg-white/[0.03] py-2">
                <div className="kpi text-lg" style={{ color: statusColor(k) }}>
                  {rb[k] ?? 0}
                </div>
                <div className="truncate px-1 text-[10px] uppercase tracking-wider text-muted">{t(`status.${k}`)}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
