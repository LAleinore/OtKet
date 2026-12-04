import { Languages, Lock, Save, ShieldCheck, SlidersHorizontal, Users } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Card, Empty, PageHeader } from '../components/ui';
import { useFetch } from '../hooks/useData';
import { roleAtLeast, useStore } from '../hooks/useStore';
import { LOCALES, useLocale, useT } from '../i18n';
import { api } from '../services/api';
import type { User } from '../types';

type Th = Record<string, number>;
const FIELDS: { k: string; label: string; unit: string; step: number }[] = [
  { k: 'temp_warning', label: 'Temperature warning', unit: '°C', step: 1 },
  { k: 'temp_critical', label: 'Temperature critical', unit: '°C', step: 1 },
  { k: 'smoke_warning', label: 'Smoke warning', unit: 'index', step: 0.01 },
  { k: 'smoke_critical', label: 'Smoke critical', unit: 'index', step: 0.01 },
  { k: 'temp_rate_critical', label: 'Rate-of-rise critical', unit: '°C/min', step: 0.5 },
  { k: 'stale_after_seconds', label: 'Sensor data stale after', unit: 's', step: 1 },
];

export default function Settings() {
  const t = useT();
  const { locale, setLocale } = useLocale();
  const { user, requireAuth } = useStore();
  const isAdmin = roleAtLeast(user, 'ADMIN');
  const { data, reload } = useFetch<{ values: Th; defaults: Th }>('/api/settings/thresholds');
  const { data: users } = useFetch<User[]>(isAdmin ? '/api/users' : null, [isAdmin]);
  const [form, setForm] = useState<Th>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    if (data) setForm(data.values);
  }, [data]);

  const save = () =>
    requireAuth(async () => {
      setMsg(null);
      try {
        await api('/api/settings/thresholds', { method: 'PUT', json: form });
        setMsg({ ok: true, text: 'Thresholds saved. The safety rule engine uses them from the next tick.' });
        reload();
      } catch (e) {
        setMsg({ ok: false, text: (e as Error).message });
      }
    });

  return (
    <div className="space-y-5">
      <PageHeader title={t('settings.title')} />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title={<span className="flex items-center gap-2"><Languages size={14} /> {t('set.language')}</span>}>
          <div className="flex gap-2">
            {LOCALES.map((l) => (
              <button key={l.code} onClick={() => setLocale(l.code)} className={locale === l.code ? 'btn-primary' : 'btn-ghost'}>
                {l.label}
              </button>
            ))}
          </div>
          <p className="mt-3 text-xs text-muted">{t('set.langNote')}</p>
        </Card>
        <Card title={<span className="flex items-center gap-2"><ShieldCheck size={14} /> {t('set.account')}</span>}>
          {user ? (
            <div className="space-y-1 text-sm">
              <div><span className="text-muted">{t('set.user')}:</span> {user.full_name} ({user.username})</div>
              <div><span className="text-muted">Email:</span> {user.email}</div>
              <div><span className="text-muted">{t('set.role')}:</span> <b>{user.role}</b></div>
              <p className="pt-2 text-xs text-muted">{t('set.roles')}</p>
            </div>
          ) : (
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm text-muted">{t('set.publicMode')}</span>
              <button className="btn-primary" onClick={() => requireAuth(() => undefined)}>{t('top.signIn')}</button>
            </div>
          )}
        </Card>
      </div>

      <Card title={<span className="flex items-center gap-2"><SlidersHorizontal size={14} /> {t('set.thresholds')}</span>} actions={!isAdmin && <span className="flex items-center gap-1 text-xs text-muted"><Lock size={12} /> {t('set.adminOnly')}</span>}>
        {data ? (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {FIELDS.map((f) => (
                <label key={f.k} className="block">
                  <span className="label">{t(`set.f.${f.k}`)} ({f.unit === 'index' ? t('sn.index') : f.unit})</span>
                  <input type="number" step={f.step} className="input font-mono" value={form[f.k] ?? ''} disabled={!isAdmin} onChange={(e) => setForm({ ...form, [f.k]: Number(e.target.value) })} />
                  <span className="mt-1 block text-[11px] text-muted">default {data.defaults[f.k]}</span>
                </label>
              ))}
            </div>
            <div className="mt-4 flex items-center gap-3">
              <button className="btn-primary" onClick={save} disabled={!!user && !isAdmin}>
                <Save size={15} /> {t('set.save')}
              </button>
              <button className="btn-ghost" disabled={!isAdmin} onClick={() => setForm(data.defaults)}>{t('set.restore')}</button>
              {msg && <span className={`text-sm ${msg.ok ? 'text-ok' : 'text-crit'}`}>{msg.text}</span>}
            </div>
            <p className="mt-3 text-xs text-muted">{t('set.thresholdNote')}</p>
          </>
        ) : (
          <Empty>{t('common.loading')}</Empty>
        )}
      </Card>

      {isAdmin && (
        <Card title={<span className="flex items-center gap-2"><Users size={14} /> {t('set.users')}</span>} bodyClass="p-0">
          <table className="table-base">
            <thead>
              <tr><th>{t('set.username')}</th><th>{t('set.name')}</th><th>Email</th><th>{t('set.role')}</th></tr>
            </thead>
            <tbody>
              {(users ?? []).map((u) => (
                <tr key={u.id}><td className="font-mono text-xs">{u.username}</td><td>{u.full_name}</td><td className="text-xs">{u.email}</td><td><span className="chip bg-primary/15 text-primary">{u.role}</span></td></tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <Card title={t('set.about')}>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
          <li>{t('set.real')}</li>
          <li>{t('set.simulated')}</li>
          <li>{t('set.notIncluded')}</li>
        </ul>
      </Card>
    </div>
  );
}
