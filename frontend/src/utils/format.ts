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
  if (s < 5) return 'just now';
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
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

export const eventLabel = (t: string) => EVENT_LABELS[t] ?? t.replace(/_/g, ' ');
