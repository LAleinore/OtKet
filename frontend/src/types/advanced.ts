import type { EventItem, Incident } from './index';

export type XY = [number, number];
export type Verification = 'AI_DETECTED' | 'MANUALLY_CORRECTED' | 'APPROVED';

export interface BuildingSummary {
  id: number;
  name: string;
  address: string;
  floors_count: number;
  latitude: number | null;
  longitude: number | null;
  processing_status: 'DRAFT' | 'PROCESSING' | 'NEEDS_REVIEW' | 'FAILED' | 'PUBLISHED' | 'CHANGES_PENDING';
  approval_status: 'PENDING' | 'APPROVED';
  approved_by: string | null;
  approved_at: string | null;
  is_demo: boolean;
  monitored_rooms: number;
  routable: boolean;
  changes_pending: boolean;
}

export interface Geometry {
  type: 'Polygon' | 'Point' | 'LineString';
  coordinates: any;
}

export interface BObject {
  id: number;
  floor_id: number;
  object_type: 'room' | 'corridor' | 'wall' | 'door' | 'window' | 'stairs' | 'elevator' | 'exit' | 'label';
  geometry: Geometry;
  properties: { name?: string; room_type?: string; stair_group?: string; occupiable?: boolean; width_m?: number; label_missing?: boolean; recognition_notes?: string[] };
  confidence: number | null;
  verification_status: Verification;
  source: 'ai' | 'manual' | 'seed';
  room_id: number | null;
  updated_at: string | null;
  updated_by: string | null;
}

export interface Recommendation {
  id: number;
  floor_id: number;
  room_object_id: number | null;
  room_id: number | null;
  sensor_type: string;
  coordinates: XY;
  reason: string;
  confidence: number;
  approval_status: 'PROPOSED' | 'MODIFIED' | 'APPROVED' | 'REJECTED';
}

export interface FloorModel {
  id: number;
  floor_number: number;
  name: string;
  plan_width: number;
  plan_height: number;
  has_image: boolean;
  scale_m_per_px: number | null;
  scale_source: string;
  height_m: number;
  objects: BObject[];
  recommendations: Recommendation[];
}

export interface BuildingModel {
  building: BuildingSummary;
  floors: FloorModel[];
  verification_counts: Record<Verification, number>;
  notice: string;
}

export interface Blueprint {
  id: number;
  file_name: string;
  file_type: string;
  size_bytes?: number;
  processing_status: string;
  processing_log: { level: string; message: string; floor?: number }[];
  uploaded_by?: string;
  uploaded_at?: string;
}

export interface Validation {
  ok: boolean;
  errors: string[];
  warnings: string[];
  stats: Record<string, number>;
}

export interface EvacNode { id: number; floor_id: number; floor_number: number; type: 'room' | 'door' | 'stairs' | 'exit'; xy: XY; label: string; room_id: number | null }
export interface EvacEdge { id: number; a: number; b: number; floor_connection: boolean; accessible: boolean; space_object_id: number | null; distance: number; status: 'OPEN' | 'CAUTION' | 'BLOCKED'; reason: string }

export interface EvacPlan {
  building: BuildingSummary;
  available: boolean;
  message?: string;
  nodes: EvacNode[];
  edges: EvacEdge[];
  exits: { id: number; label: string; floor_number: number }[];
  danger_rooms: { room_id: number; name: string; reason: string }[];
  caution_rooms: { room_id: number; name: string; reason: string }[];
  manual_space_status?: Record<string, { status: string; reason: string; by: string; at: string }>;
}

export interface RouteInfo {
  exit: { node_id: number; label: string; floor_number: number; xy: XY };
  distance_m: number;
  estimated_time_s: number;
  floors_descended: number;
  uses_stairs: boolean;
  passes_caution: boolean;
  caution_reasons: string[];
  segments: { floor_id: number; floor_number: number; points: XY[] }[];
  edge_ids: number[];
  algorithm: string;
  expanded_nodes: number;
}

export interface RouteResult {
  status: 'OK' | 'NOT_APPROVED' | 'NO_ROOM_NODE' | 'NO_EXIT' | 'NO_ROUTE';
  message?: string;
  room_id?: number;
  room_name?: string;
  floor_number?: number;
  primary?: RouteInfo;
  alternative?: RouteInfo | null;
  notice?: string;
  comparison?: Record<string, { distance_m: number; expanded_nodes: number }>;
}

export interface DeliveryStats {
  by_status: Record<string, number>;
  by_channel: Record<string, Record<string, number>>;
  acknowledgements: Record<string, number>;
  simulated_deliveries: number;
  total: number;
}

export interface EmergencyNotificationItem {
  id: number;
  building_id: number;
  incident_id: number | null;
  incident_code: string | null;
  created_by: string;
  mode: 'MANUAL' | 'AUTOMATIC';
  level: string;
  message_type: string;
  target_zones: { floors: number[]; groups: string[]; excluded?: Record<string, number> };
  channels: string[];
  language: string;
  status: string;
  recipient_count: number;
  is_simulated: boolean;
  created_at: string;
  completed_at: string | null;
  stats?: DeliveryStats;
}

export interface AlertPreview {
  building: { id: number; name: string };
  incident: { id: number; code: string; title: string; status: string; verified: boolean; room: string; floor_number: number } | null;
  message_type: string;
  level: string;
  floors: number[];
  groups: string[] | 'all';
  channels: string[];
  language: string;
  estimated_recipients: number;
  by_channel: Record<string, number>;
  by_location: Record<string, number>;
  excluded: Record<string, number>;
  sms_preview: Record<string, { text: string; segments: number }>;
  push_preview: Record<string, { title: string; body: string }>;
  near_warning_preview: Record<string, string> | null;
  simulation: { channels: Record<string, boolean>; any_simulated: boolean; simulated_recipients: number; sms_provider: { provider: string; live: boolean; note: string } };
  duplicate_of: number | null;
  recipients_sample: { id: number; name: string; group: string; floor_number: number | null; channels: string[]; location: string; message_type: string; simulated: boolean }[];
}

export interface AlertPolicy {
  auto_staff_alert: boolean;
  staff_groups: string[];
  staff_channels: string[];
  anomaly_staff_notice: boolean;
  auto_evacuation_enabled: boolean;
  procedure_reference: string;
  auto_evacuation_approved_by: string | null;
  auto_evacuation_approved_at: string | null;
  evacuation_channels: string[];
  rate_limit_per_recipient: number;
  rate_limit_window_minutes: number;
}

export interface EmergencyStatus {
  building: { id: number; name: string; routable: boolean };
  emergency_status: 'NORMAL' | 'WARNING' | 'UNVERIFIED_ALERT' | 'VERIFIED_EMERGENCY';
  verification: string;
  incidents: (Incident & { verified: boolean; verified_by: string | null; verified_at: string | null; building_id: number })[];
  affected_rooms: { id: number; name: string; floor_number: number; status: string; temperature: number | null; smoke: number | null; risk_score: number; ai_prediction: string | null; confidence: number | null; rule_status: string | null; is_anomaly: boolean; sensors: { id: number; code: string; sensor_type: string; status: string; enabled: boolean; fault?: string | null }[] }[];
  affected_floors: number[];
  summary: Record<string, any>;
  evacuation: { blocked_edges: number; caution_edges: number; danger_rooms: { room_id: number; name: string; reason: string }[]; caution_rooms: { room_id: number; name: string; reason: string }[]; exits: { id: number; label: string; floor_number: number }[] } | null;
  recipients: { total: number; consent_granted: number };
  notifications: EmergencyNotificationItem[];
  policy: AlertPolicy;
  providers: { sms: { provider: string; live: boolean; note: string }; push: string; email_live: boolean };
  timeline: EventItem[];
}

export interface RecipientItem {
  id: number;
  building_id: number;
  user_id: number | null;
  full_name: string;
  phone: string | null;
  email: string | null;
  floor_id: number | null;
  floor_number: number | null;
  zone: string;
  group: string;
  role_title: string;
  language: 'kk' | 'ru' | 'en';
  channels: string[];
  consent_status: 'GRANTED' | 'PENDING' | 'WITHDRAWN';
  consent_at: string | null;
  registration_status: string;
  is_simulated: boolean;
  location?: { permission: string; classification: string; updated_at: string | null; source: string | null; distance_m?: number; accuracy_m?: number };
}

export interface Geofence { id: number; zone_type: string; radius: number; enabled: boolean; policy: 'IMMEDIATE' | 'WARNING' | 'NONE' }
