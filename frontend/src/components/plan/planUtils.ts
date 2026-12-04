import { useEffect, useState } from 'react';
import { getToken } from '../../services/api';
import type { XY } from '../../types/advanced';

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') ?? '';

export const VER_COLOR: Record<string, string> = {
  AI_DETECTED: '#FFBD45',
  MANUALLY_CORRECTED: '#168BFF',
  APPROVED: '#21C98B',
};

export const ROUTE = {
  primary: '#21C98B',
  alternative: '#7EE0B5',
  caution: '#FFBD45',
  blocked: '#FF4B4B',
  position: '#168BFF',
  danger: '#FF6B3D',
};

export const ptsAttr = (p: XY[]) => p.map(([x, y]) => `${x.toFixed(3)},${y.toFixed(3)}`).join(' ');

export function centroid(p: XY[]): XY {
  let a = 0, cx = 0, cy = 0;
  for (let i = 0; i < p.length; i++) {
    const [x0, y0] = p[i];
    const [x1, y1] = p[(i + 1) % p.length];
    const f = x0 * y1 - x1 * y0;
    a += f;
    cx += (x0 + x1) * f;
    cy += (y0 + y1) * f;
  }
  if (Math.abs(a) < 1e-9) {
    const n = p.length || 1;
    return [p.reduce((s, q) => s + q[0], 0) / n, p.reduce((s, q) => s + q[1], 0) / n];
  }
  return [cx / (3 * a), cy / (3 * a)];
}

export function bbox(p: XY[]) {
  const xs = p.map((q) => q[0]);
  const ys = p.map((q) => q[1]);
  return { minX: Math.min(...xs), minY: Math.min(...ys), maxX: Math.max(...xs), maxY: Math.max(...ys) };
}

/** Convert a mouse event to plan metres using the SVG's current transform. */
export function toPlan(svg: SVGSVGElement | null, e: { clientX: number; clientY: number }): XY {
  if (!svg) return [0, 0];
  const pt = svg.createSVGPoint();
  pt.x = e.clientX;
  pt.y = e.clientY;
  const m = svg.getScreenCTM();
  if (!m) return [0, 0];
  const r = pt.matrixTransform(m.inverse());
  return [r.x, r.y];
}

/** Authenticated fetch of a floor's plan image as an object URL. */
export function usePlanImage(floorId: number | null, enabled: boolean, version = 0) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!floorId || !enabled) {
      setUrl(null);
      return;
    }
    let alive = true;
    let obj: string | null = null;
    const token = getToken();
    fetch(`${BASE}/api/floors/${floorId}/plan-image`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      .then((r) => (r.ok ? r.blob() : null))
      .then((b) => {
        if (!alive || !b) return;
        obj = URL.createObjectURL(b);
        setUrl(obj);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
      if (obj) URL.revokeObjectURL(obj);
    };
  }, [floorId, enabled, version]);
  return url;
}

export const SENSOR_GLYPH: Record<string, string> = { smoke: 'S', temperature: 'T', heat: 'H', manual_call_point: 'M', sounder: 'A' };
