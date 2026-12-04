import { useMemo } from 'react';
import type { RoomState } from '../../types';
import type { BObject, EvacPlan, FloorModel, RouteInfo, XY } from '../../types/advanced';
import { useT } from '../../i18n';
import { roomVisualStatus } from '../../utils/format';
import { centroid, ptsAttr, ROUTE, SENSOR_GLYPH } from './planUtils';

/**
 * Operational 2D digital twin of one floor, drawn from the approved building model (metres).
 * Live room status, sensors, exits, evacuation graph status and computed routes are overlaid.
 * Routes are drawn from the backend graph result - never from an AI-generated image.
 */
const STATUS_FILL: Record<string, string> = { NORMAL: '#21C98B', WARNING: '#FFBD45', CRITICAL: '#FF4B4B', OFFLINE: '#7C8BA1' };

interface Props {
  floor: FloorModel;
  live: Record<number, RoomState>;
  plan: EvacPlan | null;
  route?: { primary?: RouteInfo | null; alternative?: RouteInfo | null; start?: XY | null };
  selectedRoomId?: number | null;
  onSelectRoom?: (roomId: number) => void;
  blockMode?: boolean;
  onSpaceClick?: (o: BObject) => void;
  imageUrl?: string | null;
  height?: number;
}

export default function FloorPlan2D({ floor, live, plan, route, selectedRoomId, onSelectRoom, blockMode, onSpaceClick, imageUrl, height }: Props) {
  const t = useT();
  const W = floor.plan_width;
  const H = floor.plan_height;
  const pad = Math.max(W, H) * 0.04;
  const fs = Math.max(0.3, Math.min(W, H) * 0.035);
  const spaces = floor.objects.filter((o) => ['room', 'corridor', 'stairs', 'elevator'].includes(o.object_type) && o.verification_status === 'APPROVED');
  const doors = floor.objects.filter((o) => o.object_type === 'door' && o.verification_status === 'APPROVED');
  const exits = floor.objects.filter((o) => o.object_type === 'exit' && o.verification_status === 'APPROVED');
  const sensors = floor.recommendations.filter((r) => r.approval_status === 'APPROVED');
  const danger = new Set(plan?.danger_rooms.map((d) => d.room_id) ?? []);
  const caution = new Set(plan?.caution_rooms.map((d) => d.room_id) ?? []);
  const manual = plan?.manual_space_status ?? {};

  const nodes = useMemo(() => new Map((plan?.nodes ?? []).map((n) => [n.id, n])), [plan]);
  const floorEdges = (plan?.edges ?? []).filter((e) => {
    const a = nodes.get(e.a);
    const b = nodes.get(e.b);
    return a && b && a.floor_id === floor.id && b.floor_id === floor.id;
  });
  const routeSeg = (r?: RouteInfo | null) => r?.segments.filter((s) => s.floor_id === floor.id) ?? [];
  const exitBlocked = new Set(
    (plan?.edges ?? []).filter((e) => e.status === 'BLOCKED').flatMap((e) => [e.a, e.b]),
  );

  return (
    <svg viewBox={`${-pad} ${-pad} ${W + 2 * pad} ${H + 2 * pad}`} className="w-full select-none rounded-lg bg-[#0B1626]" style={height ? { height } : undefined} role="img" aria-label={`Floor ${floor.floor_number} plan`}>
      <defs>
        <pattern id="hatchDanger" width="0.5" height="0.5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="0.5" height="0.5" fill="#FF4B4B" fillOpacity="0.25" />
          <line x1="0" y1="0" x2="0" y2="0.5" stroke="#FF4B4B" strokeWidth="0.18" strokeOpacity="0.8" />
        </pattern>
        <pattern id="hatchStairs" width="0.45" height="0.45" patternUnits="userSpaceOnUse">
          <rect width="0.45" height="0.45" fill="#16283F" />
          <line x1="0" y1="0" x2="0.45" y2="0" stroke="#3B5A80" strokeWidth="0.08" />
        </pattern>
        <marker id="arrowG" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="4" markerHeight="4" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill={ROUTE.primary} />
        </marker>
      </defs>
      {imageUrl && <image href={imageUrl} x={0} y={0} width={W} height={H} preserveAspectRatio="none" opacity={0.18} />}
      <rect x={0} y={0} width={W} height={H} fill="none" stroke="#2A4566" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />

      {spaces.map((o) => {
        const p = o.geometry.coordinates as XY[];
        const st = manual[String(o.id)]?.status;
        const lv = o.room_id ? live[o.room_id] : undefined;
        const offline = !!lv?.sensors.some((s) => !s.enabled || s.status !== 'online' || s.fault);
        const vis = lv ? roomVisualStatus(lv.status, offline) : 'NORMAL';
        const isDanger = (o.room_id && danger.has(o.room_id)) || st === 'BLOCKED';
        const isCaution = (o.room_id && caution.has(o.room_id)) || st === 'CAUTION';
        let fill = '#12233A';
        let op = 0.9;
        if (o.object_type === 'room') {
          fill = STATUS_FILL[vis];
          op = vis === 'NORMAL' ? 0.16 : vis === 'CRITICAL' ? 0.55 : 0.35;
        } else if (o.object_type === 'stairs') fill = 'url(#hatchStairs)';
        else if (o.object_type === 'elevator') fill = '#0A1422';
        const sel = o.room_id != null && o.room_id === selectedRoomId;
        const c = centroid(p);
        const clickable = blockMode ? o.object_type !== 'elevator' : o.object_type === 'room' && o.room_id != null;
        return (
          <g
            key={o.id}
            className={clickable ? 'cursor-pointer' : ''}
            onClick={() => {
              if (blockMode) onSpaceClick?.(o);
              else if (o.room_id) onSelectRoom?.(o.room_id);
            }}
            data-testid={`plan-space-${o.id}`}
          >
            <polygon points={ptsAttr(p)} fill={fill} fillOpacity={op} stroke={sel ? '#36D5F2' : '#3A5878'} strokeWidth={sel ? 2.5 : 1} vectorEffect="non-scaling-stroke" className={vis === 'CRITICAL' ? 'pulse-critical' : ''} />
            {isDanger && <polygon points={ptsAttr(p)} fill="url(#hatchDanger)" stroke={ROUTE.blocked} strokeWidth={2} vectorEffect="non-scaling-stroke" pointerEvents="none" />}
            {!isDanger && isCaution && <polygon points={ptsAttr(p)} fill="none" stroke={ROUTE.caution} strokeWidth={2} strokeDasharray="6 4" vectorEffect="non-scaling-stroke" pointerEvents="none" />}
            {o.object_type === 'elevator' && (
              <g pointerEvents="none" stroke="#3B5A80" strokeWidth={1} vectorEffect="non-scaling-stroke">
                <line x1={p[0][0]} y1={p[0][1]} x2={p[2]?.[0]} y2={p[2]?.[1]} vectorEffect="non-scaling-stroke" />
                <line x1={p[1]?.[0]} y1={p[1]?.[1]} x2={p[3]?.[0]} y2={p[3]?.[1]} vectorEffect="non-scaling-stroke" />
              </g>
            )}
            {/* room label above and temperature below the centroid, where the route start and sensors sit */}
            <text x={c[0]} y={c[1] - (o.object_type === 'room' ? fs * 1.05 : 0)} fontSize={fs} textAnchor="middle" dominantBaseline="middle" fill={o.object_type === 'room' ? '#F4F7FC' : '#7F9BBD'} fontWeight={o.object_type === 'room' ? 600 : 400} pointerEvents="none" stroke="#0B1626" strokeWidth={fs * 0.18} strokeOpacity={0.7} paintOrder="stroke">
              {o.properties.name ?? o.object_type}
            </text>
            {o.object_type === 'room' && lv?.temperature != null && (
              <text x={c[0]} y={c[1] + fs * 1.15} fontSize={fs * 0.85} textAnchor="middle" dominantBaseline="middle" fill={vis === 'NORMAL' ? '#94A7BC' : STATUS_FILL[vis]} fontFamily="JetBrains Mono, monospace" pointerEvents="none">
                {lv.temperature.toFixed(1)}°C
              </text>
            )}
            {st === 'BLOCKED' && (
              <text x={c[0]} y={c[1] - fs * 2.3} fontSize={fs * 0.8} textAnchor="middle" fill={ROUTE.blocked} fontWeight={700} pointerEvents="none">⛔ {t('twin.blocked')}</text>
            )}
          </g>
        );
      })}

      {/* evacuation graph status (same-floor edges) */}
      {floorEdges.filter((e) => e.status !== 'OPEN').map((e) => {
        const a = nodes.get(e.a)!;
        const b = nodes.get(e.b)!;
        return <line key={e.id} x1={a.xy[0]} y1={a.xy[1]} x2={b.xy[0]} y2={b.xy[1]} stroke={e.status === 'BLOCKED' ? ROUTE.blocked : ROUTE.caution} strokeWidth={1.5} strokeOpacity={0.55} strokeDasharray={e.status === 'BLOCKED' ? '2 3' : '5 4'} vectorEffect="non-scaling-stroke" pointerEvents="none" />;
      })}

      {doors.map((d) => {
        const [x, y] = d.geometry.coordinates as XY;
        const s = fs * 0.45;
        return <rect key={d.id} x={x - s} y={y - s} width={2 * s} height={2 * s} fill="#C8D6E8" fillOpacity={0.85} rx={s * 0.3} pointerEvents="none" />;
      })}

      {/* sensors at their approved positions */}
      {sensors.map((r) => {
        const lv = r.room_id ? live[r.room_id] : undefined;
        const col = lv?.status === 'CRITICAL' ? '#FF4B4B' : lv?.status === 'WARNING' ? '#FFBD45' : r.sensor_type === 'temperature' ? '#36D5F2' : r.sensor_type === 'smoke' ? '#168BFF' : '#B48CFF';
        const [x, y] = r.coordinates;
        return (
          <g key={r.id} pointerEvents="none">
            <circle cx={x} cy={y} r={fs * 0.5} fill={col} fillOpacity={0.25} />
            <circle cx={x} cy={y} r={fs * 0.3} fill={col} />
            <text x={x} y={y} fontSize={fs * 0.4} textAnchor="middle" dominantBaseline="central" fill="#0B1626" fontWeight={700}>
              {SENSOR_GLYPH[r.sensor_type] ?? '?'}
            </text>
          </g>
        );
      })}

      {/* routes */}
      {routeSeg(route?.alternative).map((s, i) => (
        <polyline key={`alt${i}`} points={ptsAttr(s.points)} fill="none" stroke={ROUTE.alternative} strokeWidth={3} strokeDasharray="8 6" strokeLinejoin="round" vectorEffect="non-scaling-stroke" pointerEvents="none" />
      ))}
      {routeSeg(route?.primary).map((s, i) => (
        <polyline key={`pri${i}`} points={ptsAttr(s.points)} fill="none" stroke={ROUTE.primary} strokeWidth={5} strokeLinejoin="round" strokeLinecap="round" markerEnd="url(#arrowG)" markerMid="url(#arrowG)" vectorEffect="non-scaling-stroke" pointerEvents="none" className="route-flow" />
      ))}
      {route?.start && route.primary?.segments[0]?.floor_id === floor.id && (
        <g pointerEvents="none">
          <circle cx={route.start[0]} cy={route.start[1]} r={fs * 0.9} fill={ROUTE.position} fillOpacity={0.25} className="pulse-critical" />
          <circle cx={route.start[0]} cy={route.start[1]} r={fs * 0.45} fill={ROUTE.position} stroke="#fff" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
        </g>
      )}

      {exits.map((x) => {
        const [ex, ey] = x.geometry.coordinates as XY;
        const exitNode = plan?.nodes.find((n) => n.type === 'exit' && n.floor_id === floor.id && Math.hypot(n.xy[0] - ex, n.xy[1] - ey) < 0.05);
        const blocked = exitNode ? exitBlocked.has(exitNode.id) : false;
        const col = blocked ? ROUTE.blocked : '#21C98B';
        return (
          <g key={x.id} pointerEvents="none">
            <rect x={ex - fs * 1.3} y={ey - fs * 0.55} width={fs * 2.6} height={fs * 1.1} rx={fs * 0.2} fill={col} />
            <text x={ex} y={ey} fontSize={fs * 0.65} textAnchor="middle" dominantBaseline="central" fill="#04111F" fontWeight={800}>EXIT</text>
          </g>
        );
      })}
    </svg>
  );
}
