import { Check, Copy, Flame, HeartPulse, PhoneCall, ShieldAlert } from 'lucide-react';
import { useState } from 'react';
import { useLocale } from '../../i18n';
import type { Incident } from '../../types';
import { fmtSmoke, fmtTemp, fmtTime } from '../../utils/format';

interface Props {
  incident?: Incident | null;
  buildingName?: string | null;
  compact?: boolean;
}

const SERVICES = [
  {
    number: '101',
    icon: Flame,
    color: 'border-crit/60 bg-crit/20 text-white hover:bg-crit/35',
    label: { ru: 'Пожарная', kk: 'Өрт сөндіру', en: 'Fire Dept' },
  },
  {
    number: '112',
    icon: ShieldAlert,
    color: 'border-[#FF8A3D]/60 bg-[#FF8A3D]/20 text-white hover:bg-[#FF8A3D]/35',
    label: { ru: 'Служба ЧС', kk: 'ТЖ қызметі', en: 'Emergency' },
  },
  {
    number: '103',
    icon: HeartPulse,
    color: 'border-cyan/50 bg-cyan/15 text-ink hover:bg-cyan/25',
    label: { ru: 'Скорая', kk: 'Жедел жәрдем', en: 'Ambulance' },
  },
] as const;

const COPY = {
  ru: {
    title: 'Быстрый вызов спецслужб',
    copyBtn: 'Сводка для 101 / 112',
    copied: 'Скопировано',
    note: 'Звонок выполняется вручную через ваше устройство — автодозвон отключён.',
  },
  kk: {
    title: 'Арнайы қызметтерді жедел шақыру',
    copyBtn: '101 / 112 үшін мәлімет',
    copied: 'Көшірілді',
    note: 'Қоңырау құрылғыңыздан қолмен жасалады — автоқоңырау өшірулі.',
  },
  en: {
    title: 'Quick emergency call',
    copyBtn: 'Copy brief for 101 / 112',
    copied: 'Copied',
    note: 'Calls are placed manually from your device — no automatic dialing.',
  },
} as const;

export default function QuickCallBar({ incident, buildingName, compact = false }: Props) {
  const locale = useLocale((s) => s.locale);
  const lang: 'ru' | 'kk' | 'en' = locale === 'ru' || locale === 'kk' ? locale : 'en';
  const txt = COPY[lang];
  const [copied, setCopied] = useState(false);

  const buildBrief = () => {
    if (incident) {
      return [
        `[FireGuard 360] ${incident.severity} ${incident.code}`,
        `Здание: ${incident.building_name ?? buildingName ?? '—'}`,
        `Этаж ${incident.floor_number}, помещение: ${incident.room_name}`,
        `Температура: ${fmtTemp(incident.temperature)}, дым: ${fmtSmoke(incident.smoke)}, риск: ${incident.risk_score != null ? incident.risk_score.toFixed(0) : '—'}/100`,
        `Время: ${fmtTime(incident.timestamp)}`,
      ].join('\n');
    }
    return `[FireGuard 360] Экстренное обращение · Здание: ${buildingName ?? 'FireGuard Business Center'}`;
  };

  const copyBrief = async () => {
    try {
      await navigator.clipboard.writeText(buildBrief());
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    } catch {
      /* clipboard unavailable */
    }
  };

  return (
    <div
      className={
        compact
          ? 'mt-3 border-t border-crit/30 pt-3'
          : 'rounded-xl border border-crit/35 bg-gradient-to-r from-crit/10 via-panel to-panel p-4'
      }
      data-testid="quick-call-bar"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-crit">
          <PhoneCall size={14} />
          <span>{txt.title}</span>
        </div>
        <button
          type="button"
          onClick={copyBrief}
          className="inline-flex items-center gap-1.5 rounded-md border border-line bg-black/25 px-2.5 py-1 text-xs text-ink/90 transition hover:bg-white/10"
        >
          {copied ? <Check size={13} className="text-ok" /> : <Copy size={13} />}
          <span>{copied ? txt.copied : txt.copyBtn}</span>
        </button>
      </div>

      <div className="mt-2.5 grid grid-cols-3 gap-2">
        {SERVICES.map((s) => (
          <a
            key={s.number}
            href={`tel:${s.number}`}
            className={`flex items-center justify-center gap-2 rounded-lg border px-2.5 py-2 text-xs font-semibold transition ${s.color}`}
          >
            <s.icon size={15} className="shrink-0" />
            <span className="text-sm font-bold">{s.number}</span>
            <span className="hidden truncate opacity-90 sm:inline">· {s.label[lang]}</span>
          </a>
        ))}
      </div>

      {!compact && <p className="mt-2 text-[11px] text-muted">{txt.note}</p>}
    </div>
  );
}
