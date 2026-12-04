import { useState } from 'react';
import { useBuilding, useLiveRooms } from '../../hooks/useData';
import { useT } from '../../i18n';
import { statusColor } from '../../utils/format';
import BuildingView from './BuildingView';

/** Building model + floor selector + legend. */
export default function BuildingPanel({
  selectedRoomId,
  onSelectRoom,
  floor,
  onFloor,
  height,
}: {
  selectedRoomId: number | null;
  onSelectRoom: (id: number) => void;
  floor?: number | null;
  onFloor?: (f: number | null) => void;
  height?: number;
}) {
  const t = useT();
  const { building, error } = useBuilding();
  const live = useLiveRooms();
  const [localFloor, setLocalFloor] = useState<number | null>(null);
  const sel = floor !== undefined ? floor : localFloor;
  const setSel = onFloor ?? setLocalFloor;

  if (error) return <div className="p-6 text-sm text-crit">{error}</div>;
  if (!building) return <div className="grid h-[420px] place-items-center text-sm text-muted">{t('common.loading')}</div>;

  const floorStatus = (n: number) => {
    const rs = Object.values(live).filter((r) => r.floor_number === n);
    if (rs.some((r) => r.status === 'CRITICAL')) return 'CRITICAL';
    if (rs.some((r) => r.status === 'WARNING')) return 'WARNING';
    if (rs.some((r) => r.status === 'SENSOR_FAULT')) return 'SENSOR_FAULT';
    return 'NORMAL';
  };

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex rounded-lg border border-line bg-panel/70 p-0.5" role="tablist" aria-label="Floor selection">
          {[null, ...building.floors.map((f) => f.floor_number)].map((n) => (
            <button
              key={String(n)}
              role="tab"
              aria-selected={sel === n}
              data-testid={`floor-tab-${n ?? 'all'}`}
              onClick={() => setSel(n)}
              className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${sel === n ? 'bg-primary text-white' : 'text-muted hover:text-ink'}`}
            >
              {n !== null && <span className="h-1.5 w-1.5 rounded-full" style={{ background: statusColor(floorStatus(n)) }} />}
              {n === null ? t('building.allFloors') : `${t('building.floor')} ${n}`}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-muted">
          {[
            ['NORMAL', '#21C98B'],
            ['WARNING', '#FFBD45'],
            ['CRITICAL', '#FF4B4B'],
            ['OFFLINE', '#7C8BA1'],
          ].map(([k, c]) => (
            <span key={k} className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm" style={{ background: c, opacity: 0.8 }} />
              {t(`status.${k}`)}
            </span>
          ))}
        </div>
      </div>
      <BuildingView building={building} live={live} selectedFloor={sel} selectedRoomId={selectedRoomId} onSelectRoom={onSelectRoom} onSelectFloor={setSel} height={height} />
    </div>
  );
}
