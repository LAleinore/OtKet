import { useRef, useState } from 'react';
import type { BObject, FloorModel, Geometry, Recommendation, XY } from '../../types/advanced';
import { centroid, ptsAttr, SENSOR_GLYPH, toPlan, VER_COLOR } from './planUtils';

export type Tool = 'select' | 'room' | 'corridor' | 'stairs' | 'door' | 'exit';

interface Props {
  floor: FloorModel;
  imageUrl: string | null;
  showImage: boolean;
  showRecs: boolean;
  tool: Tool;
  readOnly: boolean;
  selectedId: number | null;
  selectedRecId: number | null;
  onSelect: (id: number | null) => void;
  onSelectRec: (id: number | null) => void;
  onCreate: (objectType: string, geometry: Geometry) => void;
  onGeometry: (id: number, geometry: Geometry) => void;
  onRecMove: (id: number, xy: XY) => void;
}

type Drag =
  | { kind: 'move'; id: number; start: XY; orig: Geometry }
  | { kind: 'vertex'; id: number; index: number; orig: Geometry }
  | { kind: 'rect'; start: XY; cur: XY }
  | { kind: 'rec'; id: number; start: XY; orig: XY };

const snap = (v: number) => Math.round(v * 20) / 20; // 5 cm grid

function translate(g: Geometry, dx: number, dy: number): Geometry {
  const mv = (c: any): any => (Array.isArray(c[0]) ? c.map(mv) : [snap(c[0] + dx), snap(c[1] + dy)]);
  return { ...g, coordinates: mv(g.coordinates) };
}

/**
 * Floor plan editor in plan metres. Colours show the verification state of every element:
 * amber = AI-detected (opacity follows confidence), blue = manually corrected, green = approved.
 */
export default function PlanEditor(p: Props) {
  const { floor } = p;
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [preview, setPreview] = useState<Record<number, Geometry>>({});
  const [recPreview, setRecPreview] = useState<Record<number, XY>>({});
  const W = floor.plan_width;
  const H = floor.plan_height;
  const pad = Math.max(W, H) * 0.04;
  const fs = Math.max(0.28, Math.min(W, H) * 0.032);
  const geo = (o: BObject) => preview[o.id] ?? o.geometry;

  const down = (e: React.PointerEvent) => {
    if (p.readOnly) return;
    const xy = toPlan(svg.current, e);
    if (p.tool === 'room' || p.tool === 'corridor' || p.tool === 'stairs') {
      setDrag({ kind: 'rect', start: xy, cur: xy });
      (e.target as Element).setPointerCapture?.(e.pointerId);
    } else if (p.tool === 'door' || p.tool === 'exit') {
      p.onCreate(p.tool, { type: 'Point', coordinates: [snap(xy[0]), snap(xy[1])] });
    } else {
      p.onSelect(null);
      p.onSelectRec(null);
    }
  };

  const move = (e: React.PointerEvent) => {
    if (!drag) return;
    const xy = toPlan(svg.current, e);
    if (drag.kind === 'rect') setDrag({ ...drag, cur: xy });
    else if (drag.kind === 'move') setPreview({ [drag.id]: translate(drag.orig, xy[0] - drag.start[0], xy[1] - drag.start[1]) });
    else if (drag.kind === 'vertex') {
      const c = (drag.orig.coordinates as XY[]).map((q) => [...q] as XY);
      c[drag.index] = [snap(xy[0]), snap(xy[1])];
      setPreview({ [drag.id]: { ...drag.orig, coordinates: c } });
    } else if (drag.kind === 'rec') setRecPreview({ [drag.id]: [snap(drag.orig[0] + xy[0] - drag.start[0]), snap(drag.orig[1] + xy[1] - drag.start[1])] });
  };

  const up = () => {
    if (!drag) return;
    if (drag.kind === 'rect') {
      const [x0, y0] = drag.start;
      const [x1, y1] = drag.cur;
      const [ax, bx] = [snap(Math.min(x0, x1)), snap(Math.max(x0, x1))];
      const [ay, by] = [snap(Math.min(y0, y1)), snap(Math.max(y0, y1))];
      if (bx - ax > 0.5 && by - ay > 0.5) {
        p.onCreate(p.tool, { type: 'Polygon', coordinates: [[ax, ay], [bx, ay], [bx, by], [ax, by]] });
      }
    } else if ((drag.kind === 'move' || drag.kind === 'vertex') && preview[drag.id]) {
      p.onGeometry(drag.id, preview[drag.id]);
    } else if (drag.kind === 'rec' && recPreview[drag.id]) {
      p.onRecMove(drag.id, recPreview[drag.id]);
    }
    setDrag(null);
    setTimeout(() => {
      setPreview({});
      setRecPreview({});
    }, 400);
  };

  const startMove = (e: React.PointerEvent, o: BObject) => {
    if (p.tool !== 'select') return;
    e.stopPropagation();
    p.onSelect(o.id);
    p.onSelectRec(null);
    if (p.readOnly || o.object_type === 'wall') return;
    setDrag({ kind: 'move', id: o.id, start: toPlan(svg.current, e), orig: o.geometry });
  };

  const objs = floor.objects;
  const spaces = objs.filter((o) => ['room', 'corridor', 'stairs', 'elevator'].includes(o.object_type));
  const order = ['corridor', 'room', 'stairs', 'elevator'];
  spaces.sort((a, b) => order.indexOf(a.object_type) - order.indexOf(b.object_type));
  const walls = objs.filter((o) => o.object_type === 'wall');
  const points = objs.filter((o) => o.object_type === 'door' || o.object_type === 'exit');
  const sel = objs.find((o) => o.id === p.selectedId);
  const labelShift = p.showRecs && floor.recommendations.length > 0 ? fs * 0.95 : 0;

  return (
    <svg
      ref={svg}
      viewBox={`${-pad} ${-pad} ${W + 2 * pad} ${H + 2 * pad}`}
      className={`w-full touch-none select-none rounded-lg bg-[#0B1626] ${p.tool === 'select' ? '' : 'cursor-crosshair'}`}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerLeave={up}
      data-testid="plan-editor"
    >
      {p.showImage && p.imageUrl && <image href={p.imageUrl} x={0} y={0} width={W} height={H} preserveAspectRatio="none" opacity={0.55} style={{ filter: 'invert(1) hue-rotate(180deg)' }} />}
      <rect x={0} y={0} width={W} height={H} fill="none" stroke="#2A4566" strokeWidth={1} strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
      {walls.map((o) => {
        const c = o.geometry.coordinates as XY[];
        return <line key={o.id} x1={c[0][0]} y1={c[0][1]} x2={c[1][0]} y2={c[1][1]} stroke="#5D7896" strokeOpacity={0.35} strokeWidth={1} vectorEffect="non-scaling-stroke" pointerEvents="none" />;
      })}
      {spaces.map((o) => {
        const g = geo(o);
        const pts = g.coordinates as XY[];
        const col = VER_COLOR[o.verification_status];
        const conf = o.verification_status === 'AI_DETECTED' ? 0.08 + 0.22 * (o.confidence ?? 0.5) : 0.18;
        const isSel = o.id === p.selectedId;
        const c = centroid(pts);
        const occ = o.properties.occupiable !== false;
        return (
          <g key={o.id} onPointerDown={(e) => startMove(e, o)} className={p.tool === 'select' ? 'cursor-move' : ''} data-testid={`obj-${o.id}`}>
            <polygon
              points={ptsAttr(pts)}
              fill={o.object_type === 'stairs' ? '#2B4466' : o.object_type === 'elevator' ? '#0A1422' : o.object_type === 'corridor' ? '#1B3150' : col}
              fillOpacity={o.object_type === 'room' ? conf : 0.75}
              stroke={isSel ? '#36D5F2' : col}
              strokeWidth={isSel ? 2.6 : 1.4}
              strokeDasharray={o.verification_status === 'AI_DETECTED' ? '6 3' : undefined}
              vectorEffect="non-scaling-stroke"
            />
            {/* with sensor suggestions visible, labels move off the centroid where the markers sit */}
            <text x={c[0]} y={c[1] - labelShift} fontSize={fs} textAnchor="middle" dominantBaseline="middle" fill={occ ? '#F4F7FC' : '#7F9BBD'} fontWeight={600} pointerEvents="none" stroke="#0B1626" strokeWidth={fs * 0.18} strokeOpacity={0.7} paintOrder="stroke">
              {o.properties.name ?? o.object_type}
            </text>
            {o.object_type === 'stairs' && o.properties.stair_group && (
              <text x={c[0]} y={c[1] + fs * 1.15 + (labelShift ? fs * 0.2 : 0)} fontSize={fs * 0.8} textAnchor="middle" fill="#9DB4D0" pointerEvents="none">
                {o.properties.stair_group}
              </text>
            )}
            {o.confidence != null && o.verification_status === 'AI_DETECTED' && o.object_type !== 'stairs' && (
              <text x={c[0]} y={c[1] + fs * 1.15 + (labelShift ? fs * 0.2 : 0)} fontSize={fs * 0.7} textAnchor="middle" fill={col} pointerEvents="none">
                {(o.confidence * 100).toFixed(0)}%
              </text>
            )}
          </g>
        );
      })}
      {points.map((o) => {
        const [x, y] = geo(o).coordinates as XY;
        const col = VER_COLOR[o.verification_status];
        const isSel = o.id === p.selectedId;
        const s = fs * (o.object_type === 'exit' ? 0.75 : 0.45);
        return (
          <g key={o.id} onPointerDown={(e) => startMove(e, o)} className={p.tool === 'select' ? 'cursor-move' : ''} data-testid={`obj-${o.id}`}>
            {o.object_type === 'exit' ? (
              <>
                <rect x={x - s * 1.6} y={y - s * 0.7} width={s * 3.2} height={s * 1.4} rx={s * 0.25} fill={col} stroke={isSel ? '#36D5F2' : '#04111F'} strokeWidth={isSel ? 2.5 : 1} vectorEffect="non-scaling-stroke" />
                <text x={x} y={y} fontSize={s * 0.85} textAnchor="middle" dominantBaseline="central" fill="#04111F" fontWeight={800} pointerEvents="none">EXIT</text>
              </>
            ) : (
              <rect x={x - s} y={y - s} width={2 * s} height={2 * s} rx={s * 0.3} fill={col} stroke={isSel ? '#36D5F2' : '#04111F'} strokeWidth={isSel ? 2.5 : 1} vectorEffect="non-scaling-stroke" />
            )}
          </g>
        );
      })}
      {p.showRecs && floor.recommendations.filter((r) => r.approval_status !== 'REJECTED').map((r: Recommendation) => {
        const [x, y] = recPreview[r.id] ?? r.coordinates;
        const col = r.approval_status === 'APPROVED' ? '#21C98B' : r.approval_status === 'MODIFIED' ? '#168BFF' : '#B48CFF';
        const isSel = r.id === p.selectedRecId;
        return (
          <g
            key={`r${r.id}`}
            className="cursor-pointer"
            onPointerDown={(e) => {
              if (p.tool !== 'select') return;
              e.stopPropagation();
              p.onSelectRec(r.id);
              p.onSelect(null);
              if (!p.readOnly) setDrag({ kind: 'rec', id: r.id, start: toPlan(svg.current, e), orig: r.coordinates });
            }}
          >
            <circle cx={x} cy={y} r={fs * 0.42} fill={col} fillOpacity={0.9} stroke={isSel ? '#fff' : '#04111F'} strokeWidth={isSel ? 2 : 0.8} vectorEffect="non-scaling-stroke" />
            <text x={x} y={y} fontSize={fs * 0.5} textAnchor="middle" dominantBaseline="central" fill="#04111F" fontWeight={800} pointerEvents="none">
              {SENSOR_GLYPH[r.sensor_type] ?? '?'}
            </text>
          </g>
        );
      })}
      {sel && sel.geometry.type === 'Polygon' && !p.readOnly && p.tool === 'select' &&
        (geo(sel).coordinates as XY[]).map(([x, y], i) => (
          <circle
            key={i}
            cx={x}
            cy={y}
            r={fs * 0.3}
            fill="#36D5F2"
            stroke="#04111F"
            strokeWidth={1}
            vectorEffect="non-scaling-stroke"
            className="cursor-pointer"
            onPointerDown={(e) => {
              e.stopPropagation();
              setDrag({ kind: 'vertex', id: sel.id, index: i, orig: sel.geometry });
            }}
          />
        ))}
      {drag?.kind === 'rect' && (
        <rect
          x={Math.min(drag.start[0], drag.cur[0])}
          y={Math.min(drag.start[1], drag.cur[1])}
          width={Math.abs(drag.cur[0] - drag.start[0])}
          height={Math.abs(drag.cur[1] - drag.start[1])}
          fill="#168BFF"
          fillOpacity={0.15}
          stroke="#168BFF"
          strokeDasharray="4 3"
          vectorEffect="non-scaling-stroke"
          pointerEvents="none"
        />
      )}
    </svg>
  );
}
