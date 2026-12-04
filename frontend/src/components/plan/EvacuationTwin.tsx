import { Ban, Navigation, Route } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useFetch, useLiveRooms } from '../../hooks/useData';
import { roleAtLeast, useStore } from '../../hooks/useStore';
import { useT, type TFn } from '../../i18n';
import { api, ApiError } from '../../services/api';
import type { BObject, BuildingModel, EvacPlan, RouteResult, XY } from '../../types/advanced';
import FloorPlan2D from './FloorPlan2D';
import { ROUTE, usePlanImage } from './planUtils';

/**
 * 2D operational digital twin + evacuation routing panel for the selected building.
 * Geometry comes from the approved model; routes come from the backend graph (A* / Dijkstra).
 */
export default function EvacuationTwin({ selectedRoomId, onSelectRoom }: { selectedRoomId: number | null; onSelectRoom: (id: number) => void }) {
  const t = useT();
  const bid = useStore((s) => s.buildingId);
  const adv = useStore((s) => s.advVersion);
  const user = useStore((s) => s.user);
  const requireAuth = useStore((s) => s.requireAuth);
  const live = useLiveRooms();
  const isOperator = roleAtLeast(user, 'OPERATOR');

  const { data: model, error: modelErr } = useFetch<BuildingModel>(bid ? `/api/buildings/${bid}/model?include_walls=false` : null, [adv]);
  const { data: plan, reload: reloadPlan } = useFetch<EvacPlan>(bid ? `/api/buildings/${bid}/evacuation` : null, [adv], { every: 4000 });
  const [floorIdx, setFloorIdx] = useState(0);
  const [algorithm, setAlgorithm] = useState<'astar' | 'dijkstra'>('astar');
  const [accessible, setAccessible] = useState(false);
  const [routeRoom, setRouteRoom] = useState<number | null>(null);
  const [route, setRoute] = useState<RouteResult | null>(null);
  const [routeErr, setRouteErr] = useState<string | null>(null);
  const [blockMode, setBlockMode] = useState(false);
  const [showImage, setShowImage] = useState(false);

  const floors = model?.floors ?? [];
  const floor = floors[floorIdx] ?? null;
  const imageUrl = usePlanImage(floor?.id ?? null, !!floor?.has_image && showImage);
  const rooms = useMemo(
    () => floors.flatMap((f) => f.objects.filter((o) => o.object_type === 'room' && o.room_id && o.verification_status === 'APPROVED').map((o) => ({ id: o.room_id!, name: o.properties.name ?? `Room ${o.room_id}`, floor: f.floor_number }))),
    [floors],
  );

  useEffect(() => setFloorIdx(0), [bid]);
  useEffect(() => {
    setRoute(null);
    setRouteRoom(null);
  }, [bid]);
  // follow room selection made elsewhere on the page
  useEffect(() => {
    if (selectedRoomId && rooms.some((r) => r.id === selectedRoomId)) setRouteRoom(selectedRoomId);
  }, [selectedRoomId, rooms]);

  // Recompute when the route inputs or the hazard picture change.
  const hazardKey = plan ? [plan.danger_rooms.map((d) => d.room_id).join(','), plan.caution_rooms.map((d) => d.room_id).join(','), plan.edges.filter((e) => e.status !== 'OPEN').map((e) => e.id + e.status).join(',')].join('|') : '';
  useEffect(() => {
    if (!routeRoom) {
      setRoute(null);
      setRouteErr(null);
      return;
    }
    if (!bid || !plan?.available) return;
    let alive = true;
    api<RouteResult>(`/api/buildings/${bid}/evacuation/route?room_id=${routeRoom}&algorithm=${algorithm}&accessible=${accessible}&compare=true`)
      .then((r) => {
        if (!alive) return;
        setRoute(r);
        setRouteErr(null);
        const fn = r.primary?.segments[0]?.floor_number;
        const idx = floors.findIndex((f) => f.floor_number === fn);
        if (idx >= 0 && r.room_id !== route?.room_id) setFloorIdx(idx);
      })
      .catch((e) => alive && setRouteErr(e instanceof ApiError ? e.message : String(e)));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bid, routeRoom, algorithm, accessible, hazardKey, plan?.available]);

  const toggleSpace = (o: BObject) => {
    requireAuth(async () => {
      const cur = plan?.manual_space_status?.[String(o.id)]?.status;
      const next = cur === 'BLOCKED' ? 'OPEN' : 'BLOCKED';
      const reason = next === 'BLOCKED' ? window.prompt(t('twin.blockPrompt', { name: o.properties.name ?? o.object_type }), t('twin.blockDefault')) : t('twin.reopened');
      if (reason === null) return;
      try {
        await api(`/api/buildings/${bid}/evacuation/space-status`, { method: 'POST', json: { object_id: o.id, status: next, reason } });
        reloadPlan();
      } catch (e) {
        setRouteErr(e instanceof ApiError ? e.message : String(e));
      }
    });
  };

  if (modelErr) return <div className="p-6 text-sm text-crit">{modelErr}</div>;
  if (!model) return <div className="grid h-[420px] place-items-center text-sm text-muted">{t('common.loading')}</div>;
  if (!floors.length) return <div className="grid h-[300px] place-items-center text-sm text-muted">{t('des.noFloors')}</div>;

  const start: XY | null = route?.primary?.segments[0]?.points[0] ?? null;
  const fmtTime = (s: number) => {
    const total = Math.round(s);
    return total >= 60 ? `${Math.floor(total / 60)} ${t('twin.min')} ${total % 60} ${t('twin.sec')}` : `${total} ${t('twin.sec')}`;
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex rounded-lg border border-line bg-panel/70 p-0.5" role="tablist" aria-label="Floor selection (2D)">
          {floors.map((f, i) => (
            <button key={f.id} role="tab" aria-selected={i === floorIdx} onClick={() => setFloorIdx(i)} className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${i === floorIdx ? 'bg-primary text-white' : 'text-muted hover:text-ink'}`}>
              {t('building.floor')} {f.floor_number}
              {route?.primary?.segments.some((s) => s.floor_id === f.id) && <span className="ml-1.5 inline-block h-1.5 w-1.5 rounded-full" style={{ background: ROUTE.primary }} />}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-muted">
          {[
            [ROUTE.primary, t('twin.legend.open')],
            [ROUTE.caution, t('twin.legend.caution')],
            [ROUTE.blocked, t('twin.legend.blocked')],
            [ROUTE.position, t('twin.legend.position')],
            [ROUTE.danger, t('twin.legend.danger')],
          ].map(([c, l]) => (
            <span key={l} className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm" style={{ background: c }} />
              {l}
            </span>
          ))}
          {floor?.has_image && (
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={showImage} onChange={(e) => setShowImage(e.target.checked)} /> {t('des.showImage')}
            </label>
          )}
        </div>
      </div>

      {floor && (
        <FloorPlan2D
          floor={floor}
          live={live}
          plan={plan?.available ? plan : null}
          route={route?.status === 'OK' ? { primary: route.primary, alternative: route.alternative, start } : undefined}
          selectedRoomId={selectedRoomId}
          onSelectRoom={(id) => {
            onSelectRoom(id);
            setRouteRoom(id);
          }}
          blockMode={blockMode}
          onSpaceClick={toggleSpace}
          imageUrl={imageUrl}
        />
      )}

      {!plan?.available ? (
        <div className="rounded-lg border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">{plan?.message ?? t('twin.notRoutable')}</div>
      ) : (
        <div className="grid gap-3 rounded-lg border border-line bg-panel/50 p-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
          <div className="space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-muted">
              <Route size={14} /> {t('twin.route')}
            </div>
            <select className="input" value={routeRoom ?? ''} onChange={(e) => setRouteRoom(e.target.value ? Number(e.target.value) : null)} aria-label={t('twin.from')} data-testid="route-room">
              <option value="">{t('twin.from')}…</option>
              {rooms.map((r) => (
                <option key={r.id} value={r.id}>
                  F{r.floor} · {r.name}
                </option>
              ))}
            </select>
            <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
              <label className="flex items-center gap-1.5">
                {t('twin.algorithm')}
                <select className="rounded-md border border-line bg-panel px-2 py-1 text-xs text-ink" value={algorithm} onChange={(e) => setAlgorithm(e.target.value as 'astar' | 'dijkstra')}>
                  <option value="astar">A*</option>
                  <option value="dijkstra">Dijkstra</option>
                </select>
              </label>
              <label className="flex items-center gap-1.5">
                <input type="checkbox" checked={accessible} onChange={(e) => setAccessible(e.target.checked)} /> {t('twin.accessible')}
              </label>
            </div>
            {isOperator || !user ? (
              <button className={`btn w-full border text-xs ${blockMode ? 'border-crit/60 bg-crit/15 text-crit' : 'border-line bg-panel/60 text-ink'}`} onClick={() => setBlockMode((v) => !v)} data-testid="block-mode">
                <Ban size={14} /> {blockMode ? t('twin.blockHint') : `${t('twin.block')} / ${t('twin.unblock')}`}
              </button>
            ) : null}
            <p className="text-[11px] leading-snug text-muted">{t('twin.notice')}</p>
          </div>
          <div className="min-w-0 text-sm">
            {routeErr && <div className="text-crit">{routeErr}</div>}
            {!route && !routeErr && <div className="flex h-full items-center justify-center gap-2 py-6 text-xs text-muted"><Navigation size={14} /> {t('twin.from')}…</div>}
            {route && route.status !== 'OK' && <div className="rounded-md bg-crit/10 px-3 py-2 text-crit">{route.message ?? route.status}</div>}
            {route?.status === 'OK' && route.primary && (
              <div className="space-y-2" data-testid="route-result">
                <RouteLine color={ROUTE.primary} label={t('twin.primary')} r={route.primary} fmtTime={fmtTime} t={t} />
                {route.alternative ? <RouteLine color={ROUTE.alternative} label={t('twin.alternative')} r={route.alternative} fmtTime={fmtTime} t={t} dashed /> : <div className="text-xs text-muted">{t('twin.noAlt')}</div>}
                {route.comparison && (
                  <div className="flex flex-wrap gap-x-4 gap-y-0.5 border-t border-line pt-2 font-mono text-[11px] text-muted">
                    {Object.entries(route.comparison).map(([k, v]) => (
                      <span key={k}>
                        {k === 'astar' ? 'A*' : 'Dijkstra'}: {v.distance_m.toFixed(1)} m · {t('twin.nodesExpanded', { n: v.expanded_nodes })}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function RouteLine({ color, label, r, fmtTime, t, dashed }: { color: string; label: string; r: NonNullable<RouteResult['primary']>; fmtTime: (s: number) => string; t: TFn; dashed?: boolean }) {
  return (
    <div className="rounded-md bg-white/[0.03] px-3 py-2">
      <div className="flex items-center gap-2">
        <span className="h-0.5 w-6" style={{ background: dashed ? `repeating-linear-gradient(90deg, ${color} 0 5px, transparent 5px 8px)` : color }} />
        <span className="text-xs font-semibold" style={{ color }}>{label}</span>
        <span className="ml-auto truncate text-xs">
          {t('twin.exit')}: <b>{r.exit.label}</b> (F{r.exit.floor_number})
        </span>
      </div>
      <div className="mt-1 flex flex-wrap gap-x-4 text-xs text-muted">
        <span>{t('twin.distance')}: <b className="text-ink">{r.distance_m.toFixed(1)} m</b></span>
        <span>{t('twin.time')}: <b className="text-ink">{fmtTime(r.estimated_time_s)}</b></span>
        {r.floors_descended > 0 && <span>{t('twin.byStairs', { n: r.floors_descended })}</span>}
        {r.passes_caution && <span className="text-warn">⚠ {r.caution_reasons.join('; ') || t('twin.passesCaution')}</span>}
      </div>
    </div>
  );
}
