import { useLocale } from '../i18n';
import type { Status } from '../types';

export const STATUS_COLOR: Record<string, string> = {
  NORMAL: '#21C98B',
  WARNING: '#FFBD45',
  CRITICAL: '#FF4B4B',
  SENSOR_FAULT: '#7C8BA1',
  OFFLINE: '#7C8BA1',
  EMERGENCY: '#FF4B4B',
  INFO: '#36D5F2',
};

export const SEVERITY_COLOR: Record<string, string> = {
  INFO: '#36D5F2',
  WARNING: '#FFBD45',
  CRITICAL: '#FF4B4B',
};

export function statusColor(s?: string | null) {
  return STATUS_COLOR[s ?? 'NORMAL'] ?? '#94A7BC';
}

export function fmtTemp(v: number | null | undefined) {
  if (v === null || v === undefined) return '—';
  return `${v.toFixed(1)} °C`;
}

export function fmtSmoke(v: number | null | undefined) {
  if (v === null || v === undefined) return '—';
  return v.toFixed(3);
}

export function fmtPct(v: number | null | undefined, digits = 0) {
  if (v === null || v === undefined) return '—';
  return `${(v * 100).toFixed(digits)}%`;
}

export function fmtTime(iso?: string | null, withDate = false) {
  if (!iso) return '—';
  const d = new Date(iso);
  return withDate
    ? d.toLocaleString(undefined, { month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })
    : d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function timeAgo(iso?: string | null) {
  if (!iso) return '—';
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  const locale = useLocale.getState().locale;
  let rtf: Intl.RelativeTimeFormat | null = null;
  try {
    rtf = new Intl.RelativeTimeFormat(locale, { numeric: 'auto', style: 'narrow' });
  } catch {
    rtf = null;
  }
  if (!rtf) {
    if (s < 5) return 'just now';
    if (s < 60) return `${Math.floor(s)}s ago`;
    if (s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
    return `${Math.floor(s / 86400)}d ago`;
  }
  if (s < 5) return rtf.format(0, 'second');
  if (s < 60) return rtf.format(-Math.floor(s), 'second');
  if (s < 3600) return rtf.format(-Math.floor(s / 60), 'minute');
  if (s < 86400) return rtf.format(-Math.floor(s / 3600), 'hour');
  return rtf.format(-Math.floor(s / 86400), 'day');
}

export function fmtDuration(sec?: number | null) {
  if (sec === null || sec === undefined) return '—';
  if (sec < 60) return `${sec.toFixed(0)} s`;
  if (sec < 3600) return `${(sec / 60).toFixed(1)} min`;
  return `${(sec / 3600).toFixed(1)} h`;
}

export function roomVisualStatus(status: Status, sensorsOffline: boolean): string {
  if (status === 'CRITICAL' || status === 'WARNING') return status;
  if (status === 'SENSOR_FAULT' || sensorsOffline) return 'OFFLINE';
  return 'NORMAL';
}

export const EVENT_LABELS: Record<string, string> = {
  critical_alert: 'Critical alert',
  warning: 'Warning',
  sensor_fault: 'Sensor fault',
  ai_anomaly: 'AI anomaly',
  emergency_alert: 'Emergency alert',
  warning_alert: 'Warning alert',
  anomaly_detected: 'Anomaly detected',
  ai_classification: 'AI classification',
  temperature_anomaly: 'Temperature anomaly',
  smoke_increase: 'Smoke increase',
  sensor_connection_lost: 'Connection lost',
  sensor_activated: 'Sensor activated',
  sensor_disabled: 'Sensor disabled',
  sensor_maintenance: 'Maintenance',
  fire_simulation: 'Fire simulation',
  simulation: 'Simulation',
  simulation_reset: 'Simulation reset',
  status_normal: 'Back to normal',
  acknowledged: 'Acknowledged',
  resolved: 'Resolved',
  settings: 'Settings',
  system: 'System',
};

const EVENT_LABELS_RU: Record<string, string> = {
  critical_alert: 'Критическая тревога',
  warning: 'Предупреждение',
  sensor_fault: 'Неисправность датчика',
  ai_anomaly: 'Аномалия ИИ',
  emergency_alert: 'Тревога ЧС',
  warning_alert: 'Предупреждение',
  anomaly_detected: 'Обнаружена аномалия',
  ai_classification: 'Классификация ИИ',
  temperature_anomaly: 'Температурная аномалия',
  smoke_increase: 'Рост задымления',
  sensor_connection_lost: 'Потеря связи',
  sensor_activated: 'Датчик включён',
  sensor_disabled: 'Датчик отключён',
  sensor_maintenance: 'Обслуживание',
  fire_simulation: 'Симуляция пожара',
  simulation: 'Симуляция',
  simulation_reset: 'Сброс симуляции',
  status_normal: 'Возврат к норме',
  acknowledged: 'Принято',
  resolved: 'Закрыто',
  settings: 'Настройки',
  system: 'Система',
};

const EVENT_LABELS_KK: Record<string, string> = {
  critical_alert: 'Сыни дабыл',
  warning: 'Ескерту',
  sensor_fault: 'Датчик ақауы',
  ai_anomaly: 'ЖИ аномалиясы',
  fire_simulation: 'Өрт симуляциясы',
  simulation: 'Симуляция',
  acknowledged: 'Қабылданды',
  resolved: 'Жабылды',
  system: 'Жүйе',
};

export const eventLabel = (t: string) => {
  const locale = useLocale.getState().locale;
  const local = locale === 'ru' ? EVENT_LABELS_RU : locale === 'kk' ? EVENT_LABELS_KK : EVENT_LABELS;
  return local[t] ?? EVENT_LABELS[t] ?? t.replace(/_/g, ' ');
};
