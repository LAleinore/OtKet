import { useMemo } from 'react';
import type { BuildingDetail, BuildingRoom, IsoSpace, RoomState } from '../../types';
import { roomVisualStatus } from '../../utils/format';

/**
 * Interactive isometric cut-away of the building, drawn as SVG from the floor-plan geometry
 * stored in the database (rooms carry x/y/w/h in plan units). Walls are cut low so every room
 * on every floor is visible; floors are "exploded" vertically.
 */

interface Props {
  building: BuildingDetail;
  live: Record<number, RoomState>;
  selectedFloor: number | null;
  selectedRoomId: number | null;
  onSelectRoom: (id: number) => void;
  onSelectFloor?: (floor: number | null) => void;
  height?: number;
}

const AX = { x: 0.94, y: 0.3 };
const AY = { x: -0.64, y: 0.4 };
const WALL_H = 1.1;
const PART_H = 0.32;
const SLAB = 0.28;

const FILL: Record<string, { fill: string; stroke: string; op: number }> = {
  NORMAL: { fill: '#21C98B', stroke: '#21C98B', op: 0.2 },
  WARNING: { fill: '#FFBD45', stroke: '#FFBD45', op: 0.4 },
  CRITICAL: { fill: '#FF4B4B', stroke: '#FF6B6B', op: 0.62 },
  OFFLINE: { fill: '#7C8BA1', stroke: '#9AA8BB', op: 0.32 },
};

type Pt = [number, number];

function makeProjector(S: number, ox: number, oy: number) {
  return (x: number, y: number, z = 0): Pt => [ox + (x * AX.x + y * AY.x) * S, oy + (x * AX.y + y * AY.y) * S - z * S];
}

const pts = (a: Pt[]) => a.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');

export default function BuildingView({ building, live, selectedFloor, selectedRoomId, onSelectRoom, onSelectFloor, height }: Props) {
  const W = building.plan.width;
  const D = building.plan.depth;
  const floors = useMemo(() => [...building.floors].sort((a, b) => a.floor_number - b.floor_number), [building]);
  const single = selectedFloor !== null;
  const shown = single ? floors.filter((f) => f.floor_number === selectedFloor) : floors;

  const S = single ? 36 : 28;
  const leftPad = single ? 30 : 86;
  const ox = leftPad + -AY.x * D * S;
  const plateH = (W * AX.y + D * AY.y) * S;
  const gap = 205;
  const top = WALL_H * S + 18;
  const viewW = ox + W * AX.x * S + 24;
  const viewH = top + plateH + SLAB * S + (shown.length - 1) * gap + 22;

  return (
    <svg
      viewBox={`0 0 ${viewW.toFixed(0)} ${viewH.toFixed(0)}`}
      className="w-full select-none"
      style={height ? { height } : undefined}
      role="img"
      aria-label={`${building.name} digital building model`}
    >
      <defs>
        <radialGradient id="fireGlow">
          <stop offset="0%" stopColor="#FF8A3D" stopOpacity="0.85" />
          <stop offset="60%" stopColor="#FF4B4B" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#FF4B4B" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="slabTop" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#1B3150" />
          <stop offset="100%" stopColor="#13243B" />
        </linearGradient>
        <pattern id="stairs" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-16)">
          <rect width="6" height="6" fill="#16283F" />
          <line x1="0" y1="0" x2="0" y2="6" stroke="#2D4766" strokeWidth="2" />
        </pattern>
      </defs>
      {shown
        .slice()
        .map((f, idx) => {
          const level = shown.length - 1 - idx; // bottom floor drawn lowest
          const oy = top + level * gap;
          const P = makeProjector(S, ox, oy);
          const dim = false;
          return (
            <FloorPlate
              key={f.id}
              P={P}
              S={S}
              W={W}
              D={D}
              floorNumber={f.floor_number}
              floorName={f.name}
              rooms={f.rooms}
              spaces={f.spaces}
              live={live}
              plan={building.plan}
              selectedRoomId={selectedRoomId}
              onSelectRoom={onSelectRoom}
              onSelectFloor={onSelectFloor}
              dim={dim}
              showLabel={!single}
              large={single}
            />
          );
        })}
    </svg>
  );
}

interface PlateProps {
  P: (x: number, y: number, z?: number) => Pt;
  S: number;
  W: number;
  D: number;
  floorNumber: number;
  floorName: string;
  rooms: BuildingRoom[];
  spaces?: IsoSpace[];
  live: Record<number, RoomState>;
  plan: BuildingDetail['plan'];
  selectedRoomId: number | null;
  onSelectRoom: (id: number) => void;
  onSelectFloor?: (floor: number | null) => void;
  dim: boolean;
  showLabel: boolean;
  large: boolean;
}

function FloorPlate({ P, S, W, D, floorNumber, floorName, rooms, spaces, live, plan, selectedRoomId, onSelectRoom, onSelectFloor, showLabel, large }: PlateProps) {
  const anyCritical = rooms.some((r) => live[r.id]?.status === 'CRITICAL');
  const anyWarn = rooms.some((r) => live[r.id]?.status === 'WARNING');
  const labelPt = P(0, D, 0);
  const c = plan.corridor;
  const st = plan.stairs;
  const fontName = large ? 12 : 10;

  return (
    <g>
      {/* slab sides */}
      <polygon points={pts([P(0, D, 0), P(W, D, 0), P(W, D, -SLAB), P(0, D, -SLAB)])} fill="#0D1B2D" stroke="#22364F" strokeWidth={0.8} />
      <polygon points={pts([P(W, 0, 0), P(W, D, 0), P(W, D, -SLAB), P(W, 0, -SLAB)])} fill="#0A1626" stroke="#22364F" strokeWidth={0.8} />
      {/* slab top */}
      <polygon points={pts([P(0, 0), P(W, 0), P(W, D), P(0, D)])} fill="url(#slabTop)" stroke={anyCritical ? '#FF4B4B' : anyWarn ? '#FFBD45' : '#2A4566'} strokeWidth={anyCritical ? 1.6 : 1} />
      {/* back walls (cut-away) */}
      <polygon points={pts([P(0, 0, 0), P(W, 0, 0), P(W, 0, WALL_H), P(0, 0, WALL_H)])} fill="#1A2E49" fillOpacity={0.75} stroke="#2F4C70" strokeWidth={0.8} />
      <polygon points={pts([P(0, 0, 0), P(0, D, 0), P(0, D, WALL_H), P(0, 0, WALL_H)])} fill="#15273F" fillOpacity={0.8} stroke="#2F4C70" strokeWidth={0.8} />
      {/* window strips on back wall */}
      {Array.from({ length: 9 }).map((_, i) => (
        <polygon key={i} points={pts([P(1 + i * 2.1, 0, 0.45), P(2.3 + i * 2.1, 0, 0.45), P(2.3 + i * 2.1, 0, 0.85), P(1 + i * 2.1, 0, 0.85)])} fill="#36D5F2" fillOpacity={0.08} />
      ))}
      {spaces && spaces.length > 0 ? (
        /* corridors / stairs / lifts from the approved building model */
        spaces.map((s) => (
          <g key={s.id} pointerEvents="none">
            <polygon
              points={pts([P(s.x, s.y), P(s.x + s.w, s.y), P(s.x + s.w, s.y + s.h), P(s.x, s.y + s.h)])}
              fill={s.type === 'stairs' ? 'url(#stairs)' : s.type === 'elevator' ? '#0A1422' : '#0F2036'}
              stroke={s.type === 'stairs' ? '#2D4766' : '#22364F'}
              strokeWidth={s.type === 'corridor' ? 0.6 : 0.8}
            />
            {s.w * s.h > 1.5 && (
              <text {...txt(P(s.x + s.w / 2, s.y + s.h / 2))} fontSize={large ? 10 : 8} fill={s.type === 'corridor' ? '#4E6A8A' : '#6C88AA'} letterSpacing={s.type === 'corridor' ? '2' : undefined}>
                {s.type === 'corridor' ? 'CORRIDOR' : s.type === 'stairs' ? 'STAIRS' : 'LIFT'}
              </text>
            )}
          </g>
        ))
      ) : (
        <>
          {/* corridor */}
          <polygon points={pts([P(0, c.y), P(W, c.y), P(W, c.y + c.h), P(0, c.y + c.h)])} fill="#0F2036" stroke="#22364F" strokeWidth={0.6} />
          <text {...txt(P(W * 0.62, c.y + c.h / 2))} fontSize={large ? 10 : 8} fill="#4E6A8A" letterSpacing="2">CORRIDOR</text>
          {/* stairs */}
          <polygon points={pts([P(st.x, st.y), P(st.x + st.w, st.y), P(st.x + st.w, st.y + st.h), P(st.x, st.y + st.h)])} fill="url(#stairs)" stroke="#2D4766" strokeWidth={0.8} />
          <text {...txt(P(st.x + st.w / 2, st.y + st.h / 2))} fontSize={large ? 10 : 8} fill="#6C88AA">STAIRS</text>
        </>
      )}

      {/* rooms */}
      {rooms.map((r) => {
        const lv = live[r.id];
        const offline = !!lv?.sensors.some((s) => !s.enabled || s.status !== 'online' || s.fault);
        const vis = lv ? roomVisualStatus(lv.status, offline) : 'NORMAL';
        const f = FILL[vis];
        const { x, y, w, h } = r.layout;
        const sel = r.id === selectedRoomId;
        const lift = sel ? 0.12 : 0;
        const inset = 0.08;
        const poly = [P(x + inset, y + inset, lift), P(x + w - inset, y + inset, lift), P(x + w - inset, y + h - inset, lift), P(x + inset, y + h - inset, lift)];
        const center = P(x + w / 2, y + h / 2, lift);
        return (
          <g
            key={r.id}
            data-testid={`room-${r.code}`}
            role="button"
            tabIndex={0}
            aria-label={`${r.name}, floor ${floorNumber}, ${vis.toLowerCase()}`}
            className="cursor-pointer outline-none [&:hover_.room-fill]:brightness-150 [&:focus-visible_.room-outline]:stroke-cyan"
            onClick={(e) => {
              e.stopPropagation();
              onSelectRoom(r.id);
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                onSelectRoom(r.id);
              }
            }}
          >
            {/* partition walls on the back/left edge of each room */}
            <polygon points={pts([P(x, y, 0), P(x + w, y, 0), P(x + w, y, PART_H), P(x, y, PART_H)])} fill="#20395A" fillOpacity={0.9} />
            <polygon points={pts([P(x, y, 0), P(x, y + h, 0), P(x, y + h, PART_H), P(x, y, PART_H)])} fill="#1A3150" fillOpacity={0.9} />
            <polygon
              className={`room-fill transition-[filter] ${vis === 'CRITICAL' ? 'pulse-critical' : ''}`}
              points={pts(poly)}
              fill={f.fill}
              fillOpacity={f.op}
            />
            {vis === 'CRITICAL' && <ellipse cx={center[0]} cy={center[1]} rx={w * S * 0.55} ry={h * S * 0.32} fill="url(#fireGlow)" className="pulse-critical" pointerEvents="none" />}
            <polygon
              className="room-outline"
              points={pts(poly)}
              fill="none"
              stroke={sel ? '#36D5F2' : f.stroke}
              strokeOpacity={sel ? 1 : 0.75}
              strokeWidth={sel ? 2.4 : 1.1}
            />
            {/* sensor indicators */}
            {lv?.sensors.map((s, i) => {
              const sp = P(x + 0.55 + i * 0.6, y + 0.55, lift);
              const bad = !s.enabled || s.status !== 'online' || !!s.fault;
              const col = vis === 'CRITICAL' ? '#FF4B4B' : bad ? '#94A7BC' : s.sensor_type === 'temperature' ? '#36D5F2' : '#168BFF';
              return (
                <g key={s.id} pointerEvents="none">
                  <circle cx={sp[0]} cy={sp[1]} r={large ? 4.2 : 3.4} fill={col} fillOpacity={0.25} />
                  <circle cx={sp[0]} cy={sp[1]} r={large ? 2.2 : 1.8} fill={col} className={bad ? 'blink' : ''} />
                </g>
              );
            })}
            <text {...txt([center[0], center[1] - (large ? 7 : 5)])} fontSize={fontName} fontWeight={600} fill="#F4F7FC" pointerEvents="none">
              {r.name}
            </text>
            <text {...txt([center[0], center[1] + (large ? 9 : 7)])} fontSize={large ? 11 : 9} fill={vis === 'NORMAL' ? '#94A7BC' : f.stroke} fontFamily="JetBrains Mono, monospace" pointerEvents="none">
              {lv?.temperature != null ? `${lv.temperature.toFixed(1)}°C` : '—'}
              {vis === 'CRITICAL' ? ' ▲' : ''}
            </text>
          </g>
        );
      })}

      {showLabel && (
        <g className={onSelectFloor ? 'cursor-pointer' : ''} onClick={() => onSelectFloor?.(floorNumber)}>
          <rect x={labelPt[0] - 74} y={labelPt[1] - 34} width={62} height={34} rx={7} fill="#101E30" stroke={anyCritical ? '#FF4B4B' : anyWarn ? '#FFBD45' : '#2A4566'} />
          <text x={labelPt[0] - 43} y={labelPt[1] - 19} textAnchor="middle" fontSize={12} fontWeight={700} fill="#F4F7FC">
            F{floorNumber}
          </text>
          <text x={labelPt[0] - 43} y={labelPt[1] - 7} textAnchor="middle" fontSize={7.5} fill="#94A7BC">
            {floorName.toUpperCase().slice(0, 12)}
          </text>
        </g>
      )}
    </g>
  );
}

function txt(p: Pt) {
  return { x: p[0], y: p[1], textAnchor: 'middle' as const, dominantBaseline: 'middle' as const };
}
