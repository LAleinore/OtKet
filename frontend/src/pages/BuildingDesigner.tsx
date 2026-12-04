import { CheckCircle2, DoorOpen, FileUp, Lock, LogOut, MousePointer2, Plus, ShieldCheck, Square, Trash2, TriangleAlert, Waypoints } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import PlanEditor, { type Tool } from '../components/plan/PlanEditor';
import { usePlanImage, VER_COLOR } from '../components/plan/planUtils';
import { Card, Empty, PageHeader } from '../components/ui';
import { invalidateBuildings } from '../hooks/useData';
import { roleAtLeast, useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { api, ApiError } from '../services/api';
import type { BObject, Blueprint, BuildingModel, BuildingSummary, Geometry, Recommendation, Validation, XY } from '../types/advanced';

const ROOM_TYPES = ['office', 'meeting', 'server', 'storage', 'kitchen', 'lab', 'classroom', 'toilet', 'technical', 'lobby', 'other'];

function errText(e: unknown): string {
  if (e instanceof ApiError) {
    try {
      const d = JSON.parse(e.message);
      if (d && typeof d === 'object') return [d.message, ...(d.errors ?? [])].filter(Boolean).join(' · ');
    } catch {
      /* plain text */
    }
    return e.message;
  }
  return String(e);
}

export function BuildingStatusChip({ b }: { b: Pick<BuildingSummary, 'processing_status' | 'is_demo' | 'approval_status'> }) {
  const t = useT();
  const map: Record<string, [string, string]> = {
    PUBLISHED: ['#21C98B', t('bld.published')],
    CHANGES_PENDING: ['#FFBD45', t('bld.changesPending')],
    NEEDS_REVIEW: ['#FFBD45', t('bld.needsReview')],
    PROCESSING: ['#36D5F2', t('bld.processing')],
    FAILED: ['#FF4B4B', t('bld.failed')],
    DRAFT: ['#94A7BC', t('bld.draft')],
  };
  const [c, label] = map[b.processing_status] ?? ['#94A7BC', b.processing_status];
  return (
    <span className="chip" style={{ color: c, background: `${c}18` }}>
      {label}
    </span>
  );
}

export default function BuildingDesigner() {
  const t = useT();
  const user = useStore((s) => s.user);
  const buildings = useStore((s) => s.buildings);
  const buildingId = useStore((s) => s.buildingId);
  const selectBuilding = useStore((s) => s.selectBuilding);
  const loadBuildings = useStore((s) => s.loadBuildings);
  const requireAuth = useStore((s) => s.requireAuth);
  const isAdmin = roleAtLeast(user, 'ADMIN');
  const isOperator = roleAtLeast(user, 'OPERATOR');

  const [model, setModel] = useState<BuildingModel | null>(null);
  const [floorIdx, setFloorIdx] = useState(0);
  const [tool, setTool] = useState<Tool>('select');
  const [selId, setSelId] = useState<number | null>(null);
  const [selRec, setSelRec] = useState<number | null>(null);
  const [blueprints, setBlueprints] = useState<Blueprint[]>([]);
  const [validation, setValidation] = useState<Validation | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [showImage, setShowImage] = useState(true);
  const [showRecs, setShowRecs] = useState(true);
  const [imgVer, setImgVer] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [assumedWidth, setAssumedWidth] = useState(30);
  const [floorNo, setFloorNo] = useState('');
  const [newB, setNewB] = useState({ name: '', address: '', latitude: '', longitude: '' });
  const [approveConfirm, setApproveConfirm] = useState(false);
  const [publishConfirm, setPublishConfirm] = useState(false);

  const bid = buildingId;
  // The selected building can change while a request is in flight (e.g. right after "Create building");
  // responses for a building that is no longer selected are dropped so they cannot overwrite the new one.
  const bidRef = useRef(bid);
  bidRef.current = bid;
  const load = useCallback(async () => {
    if (!bid) return;
    try {
      const m = await api<BuildingModel>(`/api/buildings/${bid}/model`);
      if (bidRef.current !== bid) return;
      setModel(m);
      setFloorIdx((i) => Math.min(i, Math.max(0, m.floors.length - 1)));
    } catch (e) {
      if (bidRef.current === bid) setErr(errText(e));
    }
    if (isOperator) {
      api<Blueprint[]>(`/api/buildings/${bid}/blueprints`)
        .then((list) => bidRef.current === bid && setBlueprints(list))
        .catch(() => bidRef.current === bid && setBlueprints([]));
    } else {
      setBlueprints([]);
    }
  }, [bid, isOperator]);

  useEffect(() => {
    setModel(null);
    setBlueprints([]);
    setErr(null);
    setValidation(null);
    setSelId(null);
    setSelRec(null);
    setFloorIdx(0);
    load();
  }, [load]);

  const floor = model?.floors[floorIdx] ?? null;
  const imageUrl = usePlanImage(floor?.id ?? null, !!floor?.has_image && showImage, imgVer);
  const locked = !isAdmin || !!model?.building.is_demo;
  const sel = floor?.objects.find((o) => o.id === selId) ?? null;
  const rec = floor?.recommendations.find((r) => r.id === selRec) ?? null;

  const run = async (label: string, fn: () => Promise<unknown>, after?: (r: any) => void) => {
    setBusy(label);
    setErr(null);
    setMsg(null);
    try {
      const r = await fn();
      after?.(r);
      await load();
      invalidateBuildings();
      loadBuildings();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(null);
    }
  };

  // local patch so editing feels immediate
  const patchLocal = (o: BObject) =>
    setModel((m) => m && { ...m, floors: m.floors.map((f) => (f.id === o.floor_id ? { ...f, objects: f.objects.map((x) => (x.id === o.id ? o : x)) } : f)) });
  const patchRecLocal = (r: Recommendation) =>
    setModel((m) => m && { ...m, floors: m.floors.map((f) => (f.id === r.floor_id ? { ...f, recommendations: f.recommendations.map((x) => (x.id === r.id ? r : x)) } : f)) });

  const saveObject = async (id: number, body: Record<string, unknown>) => {
    setErr(null);
    try {
      const o = await api<BObject>(`/api/objects/${id}`, { method: 'PATCH', json: body });
      patchLocal(o);
      setValidation(null);
    } catch (e) {
      setErr(errText(e));
    }
  };

  const createObject = (objectType: string, geometry: Geometry) => {
    if (!floor) return;
    const n = floor.objects.filter((o) => o.object_type === objectType).length + 1;
    const props: Record<string, unknown> =
      objectType === 'room' ? { name: `Room ${floor.floor_number}${String(n).padStart(2, '0')}`, room_type: 'office', occupiable: true }
      : objectType === 'stairs' ? { name: `Staircase`, stair_group: 'A', occupiable: false }
      : objectType === 'corridor' ? { name: `Corridor ${n}`, occupiable: false }
      : objectType === 'exit' ? { name: `Exit ${n}` }
      : {};
    run('create', () => api<BObject>(`/api/floors/${floor.id}/objects`, { method: 'POST', json: { object_type: objectType, geometry, properties: props } }), (o) => {
      setSelId(o.id);
      setTool('select');
    });
  };

  const counts = model?.verification_counts;
  const floorCounts = useMemo(() => {
    const c = { AI_DETECTED: 0, MANUALLY_CORRECTED: 0, APPROVED: 0 } as Record<string, number>;
    floor?.objects.filter((o) => o.object_type !== 'wall').forEach((o) => (c[o.verification_status] += 1));
    return c;
  }, [floor]);

  const tools: { id: Tool; icon: JSX.Element; label: string }[] = [
    { id: 'select', icon: <MousePointer2 size={15} />, label: t('des.tool.select') },
    { id: 'room', icon: <Square size={15} />, label: t('des.tool.room') },
    { id: 'corridor', icon: <Waypoints size={15} />, label: t('des.tool.corridor') },
    { id: 'stairs', icon: <span className="text-[13px] font-bold">≡</span>, label: t('des.tool.stairs') },
    { id: 'door', icon: <DoorOpen size={15} />, label: t('des.tool.door') },
    { id: 'exit', icon: <LogOut size={15} />, label: t('des.tool.exit') },
  ];

  const b = model?.building;

  return (
    <div>
      <PageHeader title={t('des.title')} subtitle={t('des.subtitle')} />

      {!user && (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-lg border border-line bg-panel px-4 py-3 text-sm">
          <span className="text-muted">{t('des.signInHint')}</span>
          <button className="btn-primary" onClick={() => requireAuth(() => undefined)}>{t('top.signIn')}</button>
        </div>
      )}
      {err && (
        <div className="mb-4 flex items-start gap-2 rounded-lg border border-crit/40 bg-crit/10 px-4 py-3 text-sm text-crit" role="alert">
          <TriangleAlert size={16} className="mt-0.5 shrink-0" />
          <span className="break-words">{err}</span>
        </div>
      )}
      {msg && <div className="mb-4 rounded-lg border border-ok/40 bg-ok/10 px-4 py-3 text-sm text-ok">{msg}</div>}

      <div className="grid gap-5 xl:grid-cols-[280px_minmax(0,1fr)_340px]">
        {/* ----------------------------------------------------- buildings column */}
        <div className="space-y-5">
          <Card title={t('bld.select')} bodyClass="p-2">
            <ul className="space-y-1">
              {buildings.map((x) => (
                <li key={x.id}>
                  <button
                    className={`w-full rounded-md px-3 py-2 text-left text-sm transition ${x.id === bid ? 'bg-primary/15 ring-1 ring-inset ring-primary/40' : 'hover:bg-white/5'}`}
                    onClick={() => selectBuilding(x.id)}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium">{x.name}</span>
                      {x.is_demo && <Lock size={13} className="shrink-0 text-muted" />}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                      <BuildingStatusChip b={x} />
                      <span>{t('bld.flRooms', { floors: x.floors_count, rooms: x.monitored_rooms })}</span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </Card>

          {isAdmin && (
            <Card title={t('des.new')}>
              <form
                className="space-y-2.5"
                onSubmit={(e) => {
                  e.preventDefault();
                  run('createB', () =>
                    api<BuildingSummary>('/api/buildings', {
                      method: 'POST',
                      json: { name: newB.name, address: newB.address, latitude: newB.latitude ? Number(newB.latitude) : null, longitude: newB.longitude ? Number(newB.longitude) : null },
                    }), (nb) => {
                    setNewB({ name: '', address: '', latitude: '', longitude: '' });
                    selectBuilding(nb.id);
                  });
                }}
              >
                <input className="input w-full" placeholder={t('des.name')} value={newB.name} onChange={(e) => setNewB({ ...newB, name: e.target.value })} required minLength={2} />
                <input className="input w-full" placeholder={t('des.address')} value={newB.address} onChange={(e) => setNewB({ ...newB, address: e.target.value })} />
                <div className="grid grid-cols-2 gap-2">
                  <input className="input w-full" placeholder={t('des.lat')} inputMode="decimal" value={newB.latitude} onChange={(e) => setNewB({ ...newB, latitude: e.target.value })} />
                  <input className="input w-full" placeholder={t('des.lon')} inputMode="decimal" value={newB.longitude} onChange={(e) => setNewB({ ...newB, longitude: e.target.value })} />
                </div>
                <button className="btn-primary w-full" disabled={!!busy}>
                  <Plus size={15} /> {t('des.create')}
                </button>
              </form>
            </Card>
          )}

          {b && !b.is_demo && isAdmin && (
            <Card title={t('des.import')}>
              <div className="space-y-2.5 text-sm">
                <p className="text-xs text-muted">{t('des.formats')}</p>
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.svg,.dxf"
                  className="block w-full text-xs file:mr-3 file:rounded-md file:border-0 file:bg-primary/20 file:px-3 file:py-1.5 file:text-primary"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                  data-testid="blueprint-file"
                />
                <label className="block text-xs text-muted">
                  {t('des.assumedWidth')}
                  <input type="number" className="input mt-1 w-full" min={3} max={500} value={assumedWidth} onChange={(e) => setAssumedWidth(Number(e.target.value))} />
                </label>
                <label className="block text-xs text-muted">
                  {t('des.floorNumber')}
                  <input type="number" className="input mt-1 w-full" value={floorNo} onChange={(e) => setFloorNo(e.target.value)} placeholder="auto" />
                </label>
                <button
                  className="btn-primary w-full"
                  disabled={!file || !!busy}
                  onClick={() => {
                    if (!file) return;
                    const fd = new FormData();
                    fd.append('file', file);
                    fd.append('assumed_width_m', String(assumedWidth));
                    if (floorNo !== '') fd.append('floor_number', floorNo);
                    run('upload', () => api(`/api/buildings/${b.id}/blueprints`, { method: 'POST', body: fd }), (r) => {
                      setMsg(t('des.uploaded', { file: r.blueprint.file_name, status: r.blueprint.processing_status }));
                      setImgVer((v) => v + 1);
                    });
                  }}
                >
                  <FileUp size={15} /> {busy === 'upload' ? t('des.analysing') : t('des.upload')}
                </button>
                <div className="border-t border-line pt-2.5">
                  <div className="mb-1.5 text-xs text-muted">{t('des.sample')}</div>
                  <div className="grid grid-cols-4 gap-1.5">
                    {(['pdf', 'png', 'svg', 'dxf'] as const).map((k) => (
                      <button
                        key={k}
                        className="btn-ghost justify-center px-2 py-1.5 text-xs uppercase"
                        disabled={!!busy}
                        onClick={() => run('sample', () => api(`/api/buildings/${b.id}/blueprints/sample`, { method: 'POST', json: { kind: k } }), (r) => {
                          setMsg(t('des.sampleImported', { kind: k.toUpperCase(), status: r.blueprint.processing_status }));
                          setImgVer((v) => v + 1);
                        })}
                      >
                        {k}
                      </button>
                    ))}
                  </div>
                  {busy === 'sample' && <div className="mt-2 text-xs text-cyan">{t('des.analysingSample')}</div>}
                </div>
              </div>
            </Card>
          )}

          {blueprints.length > 0 && (
            <Card title={t('des.processing')} bodyClass="max-h-[340px] overflow-y-auto p-4">
              {blueprints.map((bp) => (
                <div key={bp.id} className="mb-3 border-b border-line pb-3 text-xs last:mb-0 last:border-0">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium">{bp.file_name}</span>
                    <span className="chip bg-white/5">{bp.processing_status}</span>
                  </div>
                  <ul className="mt-1.5 space-y-0.5">
                    {bp.processing_log.map((l, i) => (
                      <li key={i} className={l.level === 'error' ? 'text-crit' : l.level === 'warning' ? 'text-warn' : 'text-muted'}>
                        {l.floor != null && <span className="font-mono">F{l.floor} · </span>}
                        {l.message}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </Card>
          )}
        </div>

        {/* ----------------------------------------------------- editor */}
        <div className="min-w-0 space-y-5">
          <Card
            title={
              <span className="flex flex-wrap items-center gap-2">
                {b?.name ?? '…'} {b && <BuildingStatusChip b={b} />}
              </span>
            }
            actions={
              model && model.floors.length > 0 ? (
                <div className="flex flex-wrap gap-1">
                  {model.floors.map((f, i) => (
                    <button key={f.id} className={`rounded-md px-2.5 py-1 text-xs font-medium ${i === floorIdx ? 'bg-primary text-white' : 'bg-white/5 text-muted hover:text-ink'}`} onClick={() => { setFloorIdx(i); setSelId(null); setSelRec(null); }}>
                      {f.name || `Floor ${f.floor_number}`}
                    </button>
                  ))}
                </div>
              ) : undefined
            }
          >
            {b?.is_demo && (
              <div className="mb-3 flex items-center gap-2 rounded-md bg-white/5 px-3 py-2 text-xs text-muted">
                <Lock size={14} /> {t('des.demoLocked')}
              </div>
            )}
            {!model ? (
              <Empty>{t('common.loading')}</Empty>
            ) : !floor ? (
              <Empty>{t('des.noFloors')}</Empty>
            ) : (
              <>
                <div className="mb-3 flex flex-wrap items-center gap-1.5">
                  {!locked &&
                    tools.map((x) => (
                      <button
                        key={x.id}
                        title={x.label}
                        className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs ${tool === x.id ? 'bg-primary/20 text-primary ring-1 ring-inset ring-primary/40' : 'bg-white/5 text-muted hover:text-ink'}`}
                        onClick={() => setTool(x.id)}
                        data-testid={`tool-${x.id}`}
                      >
                        {x.icon}
                        <span className="hidden 2xl:inline">{x.label}</span>
                      </button>
                    ))}
                  <div className="ml-auto flex items-center gap-3 text-xs text-muted">
                    {floor.has_image && (
                      <label className="flex items-center gap-1.5">
                        <input type="checkbox" checked={showImage} onChange={(e) => setShowImage(e.target.checked)} /> {t('des.showImage')}
                      </label>
                    )}
                    <label className="flex items-center gap-1.5">
                      <input type="checkbox" checked={showRecs} onChange={(e) => setShowRecs(e.target.checked)} /> {t('des.sensors')}
                    </label>
                  </div>
                </div>
                <PlanEditor
                  floor={floor}
                  imageUrl={imageUrl}
                  showImage={showImage}
                  showRecs={showRecs}
                  tool={locked ? 'select' : tool}
                  readOnly={locked}
                  selectedId={selId}
                  selectedRecId={selRec}
                  onSelect={setSelId}
                  onSelectRec={setSelRec}
                  onCreate={createObject}
                  onGeometry={(id, g) => saveObject(id, { geometry: g })}
                  onRecMove={async (id, xy: XY) => {
                    try {
                      patchRecLocal(await api<Recommendation>(`/api/recommendations/${id}`, { method: 'PATCH', json: { coordinates: xy } }));
                    } catch (e) {
                      setErr(errText(e));
                    }
                  }}
                />
                <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
                  {(['AI_DETECTED', 'MANUALLY_CORRECTED', 'APPROVED'] as const).map((k) => (
                    <span key={k} className="flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-sm" style={{ background: VER_COLOR[k] }} /> {t(`ver.${k}`)} · {floorCounts[k]}
                    </span>
                  ))}
                  <span className="flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#B48CFF]" /> {t('des.suggestedSensor')}
                  </span>
                  <span className="ml-auto">
                    {floor.plan_width.toFixed(1)} × {floor.plan_height.toFixed(1)} m · {t('des.scale')}: {floor.scale_source}
                  </span>
                </div>
                <p className="mt-2 text-[11px] text-muted">{t('des.modelNotice')}</p>
              </>
            )}
          </Card>
        </div>

        {/* ----------------------------------------------------- side panel */}
        <div className="space-y-5">
          {floor && (sel || rec) && (
            <Card title={t('des.selected')}>
              {sel && <ObjectPanel key={sel.id} o={sel} locked={locked} onSave={(body) => saveObject(sel.id, body)} onApprove={() => run('approve', () => api(`/api/objects/${sel.id}/approve`, { method: 'POST' }))} onDelete={() => run('delete', () => api(`/api/objects/${sel.id}`, { method: 'DELETE' }), () => setSelId(null))} />}
              {rec && (
                <div className="space-y-2 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{t(`sensor.${rec.sensor_type}`)}</span>
                    <span className="chip bg-white/5">{t(`rec.${rec.approval_status}`)}</span>
                  </div>
                  <p className="text-xs text-muted">{rec.reason}</p>
                  <p className="font-mono text-xs text-muted">
                    ({rec.coordinates[0].toFixed(2)}, {rec.coordinates[1].toFixed(2)}) m · {t('des.confidence')} {(rec.confidence * 100).toFixed(0)}%
                  </p>
                  {!locked && (
                    <div className="flex gap-2 pt-1">
                      <button className="btn-primary flex-1" onClick={() => api<Recommendation>(`/api/recommendations/${rec.id}`, { method: 'PATCH', json: { approval_status: 'APPROVED' } }).then(patchRecLocal, (e) => setErr(errText(e)))}>
                        {t('des.approve')}
                      </button>
                      <button className="btn-ghost flex-1" onClick={() => api<Recommendation>(`/api/recommendations/${rec.id}`, { method: 'PATCH', json: { approval_status: 'REJECTED' } }).then((r) => { patchRecLocal(r); setSelRec(null); }, (e) => setErr(errText(e)))}>
                        {t('des.reject')}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </Card>
          )}

          {floor && isAdmin && !b?.is_demo && <FloorSettings key={floor.id} floor={floor} onSave={(body) => run('floor', () => api(`/api/floors/${floor.id}`, { method: 'PATCH', json: body }))} />}

          {counts && (
            <Card title={t('des.counts')}>
              <div className="grid grid-cols-3 gap-2 text-center">
                {(['AI_DETECTED', 'MANUALLY_CORRECTED', 'APPROVED'] as const).map((k) => (
                  <div key={k} className="rounded-md bg-white/5 px-2 py-2">
                    <div className="kpi text-lg" style={{ color: VER_COLOR[k] }}>{counts[k] ?? 0}</div>
                    <div className="text-[10px] leading-tight text-muted">{t(`ver.${k}`)}</div>
                  </div>
                ))}
              </div>
              {floor && !locked && (
                <div className="mt-3 space-y-2 border-t border-line pt-3">
                  <label className="flex items-start gap-2 text-xs text-muted">
                    <input type="checkbox" className="mt-0.5" checked={approveConfirm} onChange={(e) => setApproveConfirm(e.target.checked)} />
                    {t('des.approveAllConfirm')}
                  </label>
                  <button
                    className="btn-ghost w-full"
                    disabled={!approveConfirm || !!busy}
                    onClick={() => run('approveAll', () => api(`/api/buildings/${b!.id}/approve-all`, { method: 'POST', json: { floor_id: floor.id, include_recommendations: true, confirm: true } }), (r) => {
                      setMsg(t('des.approvedOn', { n: r.approved, floor: floor.name || `F${floor.floor_number}` }));
                      setApproveConfirm(false);
                    })}
                  >
                    <CheckCircle2 size={15} /> {t('des.approveAll')}
                  </button>
                </div>
              )}
            </Card>
          )}

          {floor && floor.recommendations.length > 0 && (
            <Card title={t('des.sensors')} bodyClass="p-4">
              <p className="mb-2 rounded-md bg-warn/10 px-2.5 py-2 text-[11px] leading-snug text-warn">{t('des.sensorsNote')}</p>
              <ul className="max-h-[220px] space-y-1 overflow-y-auto text-xs">
                {floor.recommendations.map((r) => (
                  <li key={r.id}>
                    <button className={`flex w-full items-center justify-between gap-2 rounded px-2 py-1 text-left ${r.id === selRec ? 'bg-primary/15' : 'hover:bg-white/5'}`} onClick={() => { setSelRec(r.id); setSelId(null); }}>
                      <span>{t(`sensor.${r.sensor_type}`)}</span>
                      <span className={r.approval_status === 'APPROVED' ? 'text-ok' : r.approval_status === 'REJECTED' ? 'text-muted line-through' : 'text-[#B48CFF]'}>{t(`rec.${r.approval_status}`)}</span>
                    </button>
                  </li>
                ))}
              </ul>
              {!locked && (
                <button className="btn-ghost mt-2 w-full text-xs" disabled={!!busy} onClick={() => run('regen', () => api(`/api/buildings/${b!.id}/recommendations/regenerate`, { method: 'POST' }), (r) => setMsg(t('des.regenerated', { n: r.created })))}>
                  {t('des.regenerate')}
                </button>
              )}
            </Card>
          )}

          {b && isOperator && (
            <Card title={t('des.validation')}>
              <button className="btn-ghost w-full" disabled={!!busy} onClick={() => api<Validation>(`/api/buildings/${b.id}/validation`).then(setValidation, (e) => setErr(errText(e)))} data-testid="validate">
                <ShieldCheck size={15} /> {t('des.validate')}
              </button>
              {validation && (
                <div className="mt-3 space-y-2 text-xs">
                  <div className={`font-medium ${validation.ok ? 'text-ok' : 'text-crit'}`}>{validation.ok ? t('des.ready') : t('des.blocking', { n: validation.errors.length })}</div>
                  {validation.errors.map((e, i) => <div key={`e${i}`} className="text-crit">✕ {e}</div>)}
                  {validation.warnings.map((w, i) => <div key={`w${i}`} className="text-warn">! {w}</div>)}
                  <div className="flex flex-wrap gap-x-3 gap-y-0.5 pt-1 text-muted">
                    {Object.entries(validation.stats).map(([k, v]) => <span key={k}>{k.replace(/_/g, ' ')}: {v}</span>)}
                  </div>
                </div>
              )}
              {isAdmin && !b.is_demo && (
                <div className="mt-3 space-y-2 border-t border-line pt-3">
                  <label className="flex items-start gap-2 text-xs text-muted">
                    <input type="checkbox" className="mt-0.5" checked={publishConfirm} onChange={(e) => setPublishConfirm(e.target.checked)} data-testid="publish-confirm" />
                    {t('des.publishConfirm')}
                  </label>
                  <button
                    className="btn-primary w-full"
                    disabled={!publishConfirm || !!busy}
                    onClick={() => run('publish', () => api(`/api/buildings/${b.id}/publish`, { method: 'POST', json: { confirm: true } }), (r) => {
                      setMsg(t('des.publishedMsg', { rooms: r.created_rooms, sensors: r.created_sensors, nodes: r.graph_nodes, edges: r.graph_edges }));
                      setPublishConfirm(false);
                      setValidation(null);
                    })}
                    data-testid="publish"
                  >
                    {busy === 'publish' ? t('des.publishing') : t('des.publish')}
                  </button>
                  <p className="text-[11px] leading-snug text-muted">{t('des.publishNote')}</p>
                </div>
              )}
              {isAdmin && !b.is_demo && (
                <button
                  className="btn-ghost mt-3 w-full border-crit/40 text-xs text-crit"
                  disabled={!!busy}
                  data-testid="delete-building"
                  onClick={() => {
                    if (!window.confirm(t('des.confirmDeleteBuilding', { name: b.name }))) return;
                    const name = b.name;
                    run('deleteB', () => api(`/api/buildings/${b.id}`, { method: 'DELETE' }), () => {
                      const other = buildings.find((x) => x.id !== b.id);
                      if (other) selectBuilding(other.id);
                      setMsg(t('des.buildingDeleted', { name }));
                    });
                  }}
                >
                  <Trash2 size={14} /> {t('des.deleteBuilding')}
                </button>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

function ObjectPanel({ o, locked, onSave, onApprove, onDelete }: { o: BObject; locked: boolean; onSave: (b: Record<string, unknown>) => void; onApprove: () => void; onDelete: () => void }) {
  const t = useT();
  const [name, setName] = useState(o.properties.name ?? '');
  const [roomType, setRoomType] = useState(o.properties.room_type ?? 'office');
  const [group, setGroup] = useState(o.properties.stair_group ?? '');
  const [occ, setOcc] = useState(o.properties.occupiable !== false);
  const [type, setType] = useState(o.object_type);
  const isSpace = ['room', 'corridor', 'stairs', 'elevator'].includes(o.object_type);
  const col = VER_COLOR[o.verification_status];
  return (
    <div className="space-y-2.5 text-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-xs text-muted">#{o.id} · {o.source}</span>
        <span className="chip" style={{ color: col, background: `${col}18` }}>{t(`ver.${o.verification_status}`)}</span>
      </div>
      {o.confidence != null && (
        <div className="text-xs text-muted">
          {t('des.confidence')}: {(o.confidence * 100).toFixed(0)}%
        </div>
      )}
      {o.properties.recognition_notes && o.properties.recognition_notes.length > 0 && (
        <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-warn">
          {o.properties.recognition_notes.map((n, i) => <li key={i}>{n}</li>)}
        </ul>
      )}
      {locked ? (
        <div className="text-sm">{o.properties.name ?? o.object_type}</div>
      ) : (
        <>
          {o.object_type !== 'wall' && <input className="input w-full" value={name} onChange={(e) => setName(e.target.value)} placeholder={t('des.nameLabel')} />}
          {isSpace && (
            <select className="input w-full" value={type} onChange={(e) => setType(e.target.value as BObject['object_type'])}>
              {['room', 'corridor', 'stairs', 'elevator'].map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          )}
          {type === 'room' && (
            <label className="block text-xs text-muted">
              {t('des.roomType')}
              <select className="input mt-1 w-full" value={roomType} onChange={(e) => setRoomType(e.target.value)}>
                {ROOM_TYPES.map((x) => <option key={x}>{x}</option>)}
              </select>
            </label>
          )}
          {type === 'stairs' && (
            <label className="block text-xs text-muted">
              {t('des.stairGroup')}
              <input className="input mt-1 w-full" maxLength={4} value={group} onChange={(e) => setGroup(e.target.value.toUpperCase())} />
            </label>
          )}
          {isSpace && (
            <label className="flex items-start gap-2 text-xs text-muted">
              <input type="checkbox" className="mt-0.5" checked={occ} onChange={(e) => setOcc(e.target.checked)} /> {t('des.occupiable')}
            </label>
          )}
          <div className="flex gap-2">
            <button
              className="btn-ghost flex-1"
              onClick={() => {
                const props: Record<string, unknown> = { name: name || undefined };
                if (isSpace) props.occupiable = occ;
                if (type === 'room') props.room_type = roomType;
                if (type === 'stairs') props.stair_group = group || null;
                onSave({ properties: props, ...(type !== o.object_type ? { object_type: type } : {}) });
              }}
            >
              {t('des.save')}
            </button>
            <button className="btn-primary flex-1" disabled={o.verification_status === 'APPROVED'} onClick={onApprove}>
              {t('des.approve')}
            </button>
            <button className="btn-ghost px-2.5 text-crit" title={t('des.delete')} onClick={() => window.confirm(t('des.confirmDelete', { name: o.properties.name ?? o.object_type })) && onDelete()}>
              <Trash2 size={15} />
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function FloorSettings({ floor, onSave }: { floor: { floor_number: number; name: string; height_m: number; plan_width: number }; onSave: (b: Record<string, unknown>) => void }) {
  const t = useT();
  const [num, setNum] = useState(floor.floor_number);
  const [name, setName] = useState(floor.name);
  const [height, setHeight] = useState(floor.height_m);
  const [width, setWidth] = useState(Number(floor.plan_width.toFixed(2)));
  return (
    <Card title={t('des.floorSettings')}>
      <div className="grid grid-cols-2 gap-2 text-xs text-muted">
        <label>
          #<input type="number" className="input mt-1 w-full" value={num} onChange={(e) => setNum(Number(e.target.value))} />
        </label>
        <label>
          {t('des.height')}
          <input type="number" step="0.1" className="input mt-1 w-full" value={height} onChange={(e) => setHeight(Number(e.target.value))} />
        </label>
        <label className="col-span-2">
          {t('des.floorName')}
          <input className="input mt-1 w-full" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="col-span-2">
          {t('des.realWidth')}
          <input type="number" step="0.1" className="input mt-1 w-full" value={width} onChange={(e) => setWidth(Number(e.target.value))} />
        </label>
      </div>
      <button
        className="btn-ghost mt-3 w-full"
        onClick={() => {
          const body: Record<string, unknown> = {};
          if (num !== floor.floor_number) body.floor_number = num;
          if (name !== floor.name) body.name = name;
          if (height !== floor.height_m) body.height_m = height;
          if (Math.abs(width - floor.plan_width) > 0.01) body.real_width_m = width;
          if (Object.keys(body).length) onSave(body);
        }}
      >
        {t('des.save')}
      </button>
    </Card>
  );
}
