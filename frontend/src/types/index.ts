export type Status = 'NORMAL' | 'WARNING' | 'CRITICAL' | 'SENSOR_FAULT';
export type Severity = 'INFO' | 'WARNING' | 'CRITICAL';
export type Role = 'ADMIN' | 'OPERATOR' | 'VIEWER';

export interface LiveSensor {
  id: number;
  code: string;
  sensor_type: 'temperature' | 'smoke';
  status: 'online' | 'offline' | 'maintenance';
  enabled: boolean;
  fault?: string | null;
  last_value: number | null;
  last_seen: string | null;
}

export interface RoomState {
  id: number;
  code: string;
  name: string;
  room_type: string;
  floor_number: number;
  building_id: number;
  building_name: string;
  status: Status;
  scenario: string;
  scenario_label: string;
  temperature: number | null;
  smoke: number | null;
  risk_score: number;
  ai_prediction: Status | null;
  confidence: number | null;
  anomaly_score: number | null;
  is_anomaly: boolean;
  rule_status: Status | null;
  probabilities: Record<string, number>;
  last_update: string | null;
  sensors: LiveSensor[];
}

export interface Summary {
  building_name: string;
  total_rooms: number;
  total_sensors: number;
  active_sensors: number;
  normal_sensors: number;
  warning_sensors: number;
  critical_sensor_count: number;
  rooms_by_status: Record<Status, number>;
  system_status: 'NORMAL' | 'WARNING' | 'EMERGENCY';
  max_risk: number;
  total_buildings?: number;
  total_floors?: number;
  critical_alerts?: number;
  open_incidents?: number;
}

export interface DemoStep {
  key: string;
  label: string;
  done_at: string | null;
}

export interface SimulationStatus {
  loop_running: boolean;
  tick_seconds: number;
  tick_no: number;
  last_tick_ms: number;
  active_scenarios: { room_id: number; room_name: string; floor_number: number; scenario: string; label: string; elapsed_seconds: number }[];
  demo: { active: boolean; room_id: number | null; elapsed_seconds: number; incident_id: number | null; steps: DemoStep[]; completed: boolean };
  scenarios: { key: string; label: string }[];
}

export interface TickMessage {
  type: 'tick';
  ts: string;
  tick_no: number;
  rooms: RoomState[];
  summary: Summary;
  simulation: SimulationStatus;
}

export interface RuleReason {
  severity: Status;
  code: string;
  message: string;
}

export interface Incident {
  id: number;
  code: string;
  room_id: number;
  room_name: string | null;
  room_code: string | null;
  floor_number: number | null;
  building_name: string | null;
  severity: Severity;
  event_type: string;
  title: string;
  description: string;
  status: 'ACTIVE' | 'ACKNOWLEDGED' | 'RESOLVED';
  temperature: number | null;
  smoke: number | null;
  ai_prediction: Status | null;
  ai_confidence: number | null;
  anomaly_score: number | null;
  risk_score: number | null;
  rule_result: Status | null;
  rule_reasons: RuleReason[];
  explanation: string;
  recommended_action: string;
  is_simulated: boolean;
  timestamp: string;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_note: string;
  building_id?: number | null;
  verified?: boolean;
  verified_by?: string | null;
  verified_at?: string | null;
  timeline?: EventItem[];
}

export interface NotificationItem {
  id: number;
  incident_id: number | null;
  category: string;
  title: string;
  message: string;
  severity: Severity;
  is_read: boolean;
  created_at: string;
}

export interface EventItem {
  id: number;
  room_id: number | null;
  room_name: string | null;
  incident_id: number | null;
  event_type: string;
  severity: Severity;
  message: string;
  is_simulated: boolean;
  timestamp: string;
}

export interface Factor {
  factor: string;
  level: string;
  detail: string;
}

export interface Contribution {
  feature: string;
  value: number;
  z_score: number;
  weight: number;
  direction: string;
}

export interface Analysis {
  features: Record<string, number>;
  ai_prediction: Status;
  probabilities: Record<string, number>;
  confidence: number;
  anomaly_score: number;
  anomaly_raw: number;
  is_anomaly: boolean;
  rule_status: Status;
  rule_reasons: RuleReason[];
  final_status: Status;
  display_status?: Status;
  risk_score: number;
  risk_components: { component: string; points: number; detail: string }[];
  contributions: Contribution[];
  factors: Factor[];
  explanation: string;
  recommended_action: string;
  temperature?: number | null;
  smoke?: number | null;
  window_summary: Record<string, number | null>;
}

export interface RoomDetail extends RoomState {
  analysis: Analysis | null;
  history: { t: string; temperature: number | null; smoke: number | null; risk: number }[];
  building_name: string;
  layout: Layout;
}

export interface Layout {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface BuildingRoom {
  id: number;
  code: string;
  name: string;
  room_type: string;
  floor_id: number;
  layout: Layout;
  polygon?: [number, number][] | null;
  area_m2?: number | null;
  verification_status?: string;
}

export interface IsoSpace extends Layout {
  id: number;
  type: 'corridor' | 'stairs' | 'elevator';
  name: string | null;
}

export interface BuildingDetail {
  id: number;
  name: string;
  address: string;
  floors_count: number;
  is_demo?: boolean;
  routable?: boolean;
  processing_status?: string;
  plan: { width: number; depth: number; corridor: { y: number; h: number }; stairs: Layout };
  floors: { id: number; floor_number: number; name: string; plan_width?: number; plan_height?: number; spaces?: IsoSpace[]; rooms: BuildingRoom[] }[];
}

export interface User {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role: Role;
}

export interface SensorRow {
  id: number;
  code: string;
  sensor_type: 'temperature' | 'smoke';
  status: 'online' | 'offline' | 'maintenance';
  enabled: boolean;
  fault?: string | null;
  last_value: number | null;
  last_seen: string | null;
  room_id: number;
  room_name: string;
  room_code: string;
  floor_number: number;
  building_name: string;
  room_status: Status;
  unit: string;
}
