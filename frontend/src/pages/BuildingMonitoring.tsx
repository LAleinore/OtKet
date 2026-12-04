import { Box, Map as MapIcon, MousePointerClick } from 'lucide-react';
import { useEffect, useState } from 'react';
import BuildingPanel from '../components/building/BuildingPanel';
import EvacuationTwin from '../components/plan/EvacuationTwin';
import RoomDetail from '../components/RoomDetail';
import { Card, PageHeader, RiskBar, StatusBadge } from '../components/ui';
import { useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { fmtSmoke, fmtTemp } from '../utils/format';

export default function BuildingMonitoring() {
  const t = useT();
  const allRooms = useStore((s) => s.rooms);
  const buildingId = useStore((s) => s.buildingId);
  const buildings = useStore((s) => s.buildings);
  const building = buildings.find((b) => b.id === buildingId) ?? buildings[0];
  const [floor, setFloor] = useState<number | null>(null);
  const [room, setRoom] = useState<number | null>(null);
  const [view, setView] = useState<'3d' | '2d'>(() => (localStorage.getItem('fg360.twin') === '2d' ? '2d' : '3d'));
  const rooms = allRooms.filter((r) => !building || r.building_id == null || r.building_id === building.id);
  const list = rooms.filter((r) => floor === null || r.floor_number === floor);
  const sensors = rooms.reduce((n, r) => n + r.sensors.length, 0);

  useEffect(() => {
    setRoom(null);
    setFloor(null);
  }, [buildingId]);
  useEffect(() => {
    try {
      localStorage.setItem('fg360.twin', view);
    } catch {
      /* ignore */
    }
  }, [view]);

  return (
    <div>
      <PageHeader
        title={t('nav.building')}
        subtitle={`${building?.name ?? ''} · ${building?.floors_count ?? 0} floors · ${rooms.length} monitored rooms · ${sensors} simulated sensors`}
        actions={
          <div className="flex rounded-lg border border-line bg-panel/70 p-0.5" role="tablist" aria-label="View">
            {([
              ['3d', <Box key="i" size={14} />, t('twin.3d')],
              ['2d', <MapIcon key="i" size={14} />, t('twin.2d')],
            ] as const).map(([k, icon, label]) => (
              <button key={k} role="tab" aria-selected={view === k} onClick={() => setView(k)} data-testid={`view-${k}`} className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium ${view === k ? 'bg-primary text-white' : 'text-muted hover:text-ink'}`}>
                {icon}
                {label}
              </button>
            ))}
          </div>
        }
      />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_420px]">
        <Card title={view === '3d' ? t('twin.3d') : `${t('twin.2d')} · ${t('twin.route')}`}>
          {view === '3d' ? (
            <BuildingPanel selectedRoomId={room} onSelectRoom={setRoom} floor={floor} onFloor={setFloor} />
          ) : (
            <EvacuationTwin selectedRoomId={room} onSelectRoom={setRoom} />
          )}
        </Card>
        <Card title={t('common.details')} bodyClass="p-5 xl:max-h-[calc(100vh-190px)] xl:overflow-y-auto">
          {room ? (
            <RoomDetail roomId={room} />
          ) : (
            <div className="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted">
              <MousePointerClick size={28} className="text-primary" />
              {t('building.clickRoom')}
            </div>
          )}
        </Card>
      </div>
      <Card className="mt-5" title={floor === null ? 'All rooms' : `${t('building.floor')} ${floor}`} bodyClass="overflow-x-auto">
        {list.length === 0 ? (
          <div className="px-5 py-8 text-center text-sm text-muted">No monitored rooms - the building model has not been published yet.</div>
        ) : (
          <table className="table-base min-w-[760px]">
            <thead>
              <tr>
                <th>{t('common.room')}</th>
                <th>{t('common.floor')}</th>
                <th>{t('common.status')}</th>
                <th>{t('room.temperature')}</th>
                <th>{t('room.smoke')}</th>
                <th>AI</th>
                <th className="w-48">{t('room.risk')}</th>
                <th>{t('room.sensors')}</th>
              </tr>
            </thead>
            <tbody>
              {list.map((r) => (
                <tr key={r.id} className={`cursor-pointer ${room === r.id ? 'bg-primary/10' : ''}`} onClick={() => setRoom(r.id)}>
                  <td>
                    <div className="font-medium">{r.name}</div>
                    <div className="font-mono text-[11px] text-muted">{r.code}</div>
                  </td>
                  <td>{r.floor_number}</td>
                  <td>
                    <StatusBadge status={r.status} />
                  </td>
                  <td className="font-mono">{fmtTemp(r.temperature)}</td>
                  <td className="font-mono">{fmtSmoke(r.smoke)}</td>
                  <td className="text-xs">{r.ai_prediction ?? '—'}</td>
                  <td>
                    <RiskBar value={r.risk_score ?? 0} />
                  </td>
                  <td className="text-xs">
                    {r.sensors.filter((s) => s.enabled && s.status === 'online' && !s.fault).length}/{r.sensors.length} online
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
