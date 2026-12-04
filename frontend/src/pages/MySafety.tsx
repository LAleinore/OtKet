import { CheckCircle2, HandHelping, LocateFixed, MapPinOff, MessageSquareWarning } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Card, Empty, PageHeader, SimTag } from '../components/ui';
import { useFetch } from '../hooks/useData';
import { useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { api, ApiError } from '../services/api';
import { fmtTime } from '../utils/format';

interface Safety {
  registered: boolean;
  message?: string;
  recipient?: { full_name: string; group: string; floor_number: number | null; language: string; channels: string[]; consent_status: string; is_simulated: boolean };
  building?: { id: number; name: string; has_position: boolean };
  location?: { permission: string; classification: string; distance_m: number | null; accuracy_m: number | null; updated_at: string | null };
  active_emergencies?: { id: number; code: string; room_name: string; floor_number: number; verified: boolean; timestamp: string }[];
  messages?: { notification_id: number; message_type: string; level: string; body: string; channel: string; status: string; is_simulated: boolean; created_at: string; ack_status: string | null; acknowledged_at: string | null }[];
  privacy?: { stored: string; retention_hours: number; background: string };
}

const GEO_COLOR: Record<string, string> = { INSIDE_BUILDING: '#FF6B3D', NEAR_BUILDING: '#FFBD45', OUTSIDE_GEOFENCE: '#21C98B', LOCATION_UNKNOWN: '#94A7BC' };

/**
 * Personal safety page. Location is read with the browser Geolocation API only while this page is open
 * and only after explicit consent; the backend stores the derived zone, never coordinates.
 */
export default function MySafety() {
  const t = useT();
  const user = useStore((s) => s.user);
  const requireAuth = useStore((s) => s.requireAuth);
  const adv = useStore((s) => s.advVersion);
  const { data, reload } = useFetch<Safety>(user ? '/api/me/safety' : null, [user?.id, adv], { every: 15000 });
  const [err, setErr] = useState<string | null>(null);
  const [geoState, setGeoState] = useState<string | null>(null);
  const watch = useRef<number | null>(null);
  const lastSent = useRef(0);

  const granted = data?.location?.permission === 'GRANTED';

  const send = useCallback(
    async (pos: GeolocationPosition) => {
      if (Date.now() - lastSent.current < 20000) return; // at most every 20 s
      lastSent.current = Date.now();
      try {
        await api('/api/me/location', { method: 'POST', json: { latitude: pos.coords.latitude, longitude: pos.coords.longitude, accuracy: pos.coords.accuracy } });
        setGeoState(null);
        reload();
      } catch (e) {
        setGeoState(e instanceof ApiError ? e.message : String(e));
      }
    },
    [reload],
  );

  // Watch position only while the page is open AND consent is granted.
  useEffect(() => {
    if (!granted || !('geolocation' in navigator)) return;
    watch.current = navigator.geolocation.watchPosition(send, (e) => setGeoState(`Browser location unavailable: ${e.message}`), { enableHighAccuracy: true, maximumAge: 30000, timeout: 20000 });
    return () => {
      if (watch.current != null) navigator.geolocation.clearWatch(watch.current);
      watch.current = null;
    };
  }, [granted, send]);

  if (!user) {
    return (
      <div>
        <PageHeader title={t('my.title')} subtitle={t('my.subtitle')} />
        <Card>
          <Empty>
            <button className="btn-primary" onClick={() => requireAuth(() => undefined)}>{t('top.signIn')}</button>
          </Empty>
        </Card>
      </div>
    );
  }
  if (!data) return <PageHeader title={t('my.title')} subtitle={t('common.loading')} />;
  if (!data.registered) {
    return (
      <div>
        <PageHeader title={t('my.title')} subtitle={t('my.subtitle')} />
        <Card><Empty>{t('my.notRegistered')}</Empty></Card>
      </div>
    );
  }

  const consent = async (g: boolean) => {
    setErr(null);
    try {
      await api('/api/me/location-consent', { method: 'POST', json: { granted: g } });
      lastSent.current = 0;
      reload();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    }
  };
  const ack = async (id: number, status: 'RECEIVED' | 'SAFE' | 'NEED_HELP') => {
    setErr(null);
    try {
      await api('/api/me/acknowledge', { method: 'POST', json: { notification_id: id, status } });
      reload();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    }
  };

  const loc = data.location!;
  const cls = loc.classification;
  const r = data.recipient!;
  return (
    <div>
      <PageHeader title={t('my.title')} subtitle={t('my.subtitle')} />
      {err && <div className="mb-4 rounded-lg bg-crit/10 px-4 py-3 text-sm text-crit">{err}</div>}
      {data.active_emergencies && data.active_emergencies.length > 0 && (
        <div className="mb-5 rounded-xl border border-crit/60 bg-crit/10 p-4" role="alert">
          <div className="flex items-center gap-2 text-base font-bold text-crit">
            <MessageSquareWarning size={20} className="blink" /> {data.building?.name}
          </div>
          {data.active_emergencies.map((i) => (
            <div key={i.id} className="mt-1 text-sm">
              {i.code} · {i.room_name}, floor {i.floor_number} · {i.verified ? t('emc.verified') : t('emc.unverified')} · {fmtTime(i.timestamp)}
            </div>
          ))}
          <p className="mt-2 text-xs text-muted">{t('emc.noEmergencyServices')}</p>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
        <Card title={t('my.messages')}>
          {!data.messages?.length ? (
            <Empty>{t('my.noMessages')}</Empty>
          ) : (
            <ul className="space-y-3">
              {data.messages.map((m) => (
                <li key={m.notification_id} className={`rounded-lg border p-3 ${m.level === 'EVACUATION_COMMAND' || m.level === 'VERIFIED_EMERGENCY' ? 'border-crit/50 bg-crit/5' : 'border-line bg-panel/50'}`}>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    <span className="font-semibold uppercase text-ink">{m.message_type.replace(/_/g, ' ')}</span>
                    <span>{fmtTime(m.created_at)}</span>
                    <span>· {m.channel} · {m.status}</span>
                    {m.is_simulated && <SimTag />}
                  </div>
                  <p className="mt-1.5 whitespace-pre-line text-sm">{m.body}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    {m.ack_status ? (
                      <span className={`chip ${m.ack_status === 'NEED_HELP' ? 'bg-crit/15 text-crit' : 'bg-ok/15 text-ok'}`}>
                        {m.ack_status === 'SAFE' ? t('my.safe') : m.ack_status === 'NEED_HELP' ? t('my.needHelp') : t('my.received')} · {fmtTime(m.acknowledged_at)}
                      </span>
                    ) : null}
                    <button className="btn bg-ok/15 px-3 py-1.5 text-xs text-ok hover:bg-ok/25" onClick={() => ack(m.notification_id, 'SAFE')}>
                      <CheckCircle2 size={14} /> {t('my.safe')}
                    </button>
                    <button className="btn bg-crit/15 px-3 py-1.5 text-xs text-crit hover:bg-crit/25" onClick={() => ack(m.notification_id, 'NEED_HELP')}>
                      <HandHelping size={14} /> {t('my.needHelp')}
                    </button>
                    <button className="btn-ghost px-3 py-1.5 text-xs" onClick={() => ack(m.notification_id, 'RECEIVED')}>
                      {t('my.received')}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="space-y-5">
          <Card title={t('my.zone')}>
            <div className="flex items-center gap-3">
              <span className="grid h-11 w-11 place-items-center rounded-full" style={{ background: `${GEO_COLOR[cls]}22`, color: GEO_COLOR[cls] }}>
                {cls === 'LOCATION_UNKNOWN' ? <MapPinOff size={20} /> : <LocateFixed size={20} />}
              </span>
              <div>
                <div className="font-semibold" style={{ color: GEO_COLOR[cls] }}>{t(`geo.${cls}`)}</div>
                <div className="text-xs text-muted">
                  {loc.distance_m != null ? `${Math.round(loc.distance_m)} m ± ${Math.round(loc.accuracy_m ?? 0)} m · ` : ''}
                  {loc.updated_at ? fmtTime(loc.updated_at) : 'no recent fix'}
                </div>
              </div>
            </div>
            <div className="mt-3 text-xs text-muted">
              {data.building?.name} · {r.group} · floor {r.floor_number ?? '—'} · {r.channels.join(', ')}
            </div>
          </Card>

          <Card title={t('my.shareLocation')}>
            <p className="text-xs leading-relaxed text-muted">{t('my.consentExplain')}</p>
            <p className="mt-2 text-[11px] text-muted">{data.privacy?.background}</p>
            {!data.building?.has_position && <p className="mt-2 text-xs text-warn">This building has no map position configured, so location cannot be classified.</p>}
            {!('geolocation' in navigator) && <p className="mt-2 text-xs text-warn">This browser does not support geolocation.</p>}
            {geoState && <p className="mt-2 text-xs text-warn">{geoState}</p>}
            <div className="mt-3 flex flex-wrap gap-2">
              {granted ? (
                <>
                  <button className="btn-ghost text-xs" onClick={() => { lastSent.current = 0; navigator.geolocation?.getCurrentPosition(send, (e) => setGeoState(e.message)); }}>
                    <LocateFixed size={14} /> {t('my.updateNow')}
                  </button>
                  <button className="btn-ghost text-xs text-crit" onClick={() => consent(false)}>
                    {t('my.revoke')}
                  </button>
                </>
              ) : (
                <button className="btn-primary text-xs" onClick={() => consent(true)} data-testid="grant-location">
                  {t('my.grant')}
                </button>
              )}
            </div>
            <div className="mt-2 text-[11px] text-muted">Permission: {loc.permission}</div>
          </Card>
        </div>
      </div>
    </div>
  );
}
