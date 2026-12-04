import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../services/api';
import type { BuildingDetail, RoomState } from '../types';
import { useStore } from './useStore';

const buildingCache = new Map<number, BuildingDetail>();
let cacheVersion = -1;

/** The building selected in the UI (structure only; live values come from the store). */
export function useBuilding() {
  const buildingId = useStore((s) => s.buildingId);
  const buildings = useStore((s) => s.buildings);
  const version = useStore((s) => s.advVersion);
  const id = buildingId ?? buildings[0]?.id ?? null;
  const [building, setBuilding] = useState<BuildingDetail | null>(id ? buildingCache.get(id) ?? null : null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (cacheVersion !== version) {
      buildingCache.clear();
      cacheVersion = version;
    }
    let alive = true;
    (async () => {
      try {
        let bid = id;
        if (!bid) {
          const list = await api<{ id: number }[]>('/api/buildings');
          if (!list.length) throw new Error('No building configured');
          bid = list[0].id;
        }
        const cached = buildingCache.get(bid);
        if (cached) {
          if (alive) setBuilding(cached);
          return;
        }
        const b = await api<BuildingDetail>(`/api/buildings/${bid}`);
        buildingCache.set(bid, b);
        if (alive) {
          setBuilding(b);
          setError(null);
        }
      } catch (e) {
        if (alive) setError((e as Error).message);
      }
    })();
    return () => {
      alive = false;
    };
  }, [id, version]);
  return { building, error };
}

export function invalidateBuildings() {
  buildingCache.clear();
}

export function useLiveRooms(): Record<number, RoomState> {
  const rooms = useStore((s) => s.rooms);
  return useMemo(() => Object.fromEntries(rooms.map((r) => [r.id, r])), [rooms]);
}

/** Fetch JSON and refetch when `deps` change; optionally refresh on every live tick. */
export function useFetch<T>(path: string | null, deps: unknown[] = [], opts: { onTick?: boolean; every?: number } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const tick = useStore((s) => (opts.onTick ? s.lastTick : null));
  const counter = useRef(0);
  const load = useCallback(async () => {
    if (!path) return;
    const my = ++counter.current;
    setLoading(true);
    try {
      const d = await api<T>(path);
      if (my === counter.current) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (my === counter.current) setError((e as Error).message);
    } finally {
      if (my === counter.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => {
    load();
  }, [load]);
  useEffect(() => {
    if (opts.onTick && tick) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tick]);
  useEffect(() => {
    if (!opts.every) return;
    const id = window.setInterval(load, opts.every);
    return () => window.clearInterval(id);
  }, [load, opts.every]);
  return { data, error, loading, reload: load, setData };
}
