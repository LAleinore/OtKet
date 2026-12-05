import { create } from 'zustand';
import { api, getToken, setToken } from '../services/api';
import type { EventItem, Incident, NotificationItem, RoomState, SimulationStatus, Summary, TickMessage, User } from '../types';
import type { BuildingSummary } from '../types/advanced';
import { isSoundEnabled, playAlert, setSoundEnabled, stopAlarmLoop, unlockAudio } from '../utils/sound';

const BKEY = 'fg360.building';

export type Conn = 'connecting' | 'live' | 'polling' | 'offline';

interface State {
  rooms: RoomState[];
  summary: Summary | null;
  simulation: SimulationStatus | null;
  lastTick: string | null;
  events: EventItem[];
  notifications: NotificationItem[];
  unread: number;
  conn: Conn;
  user: User | null;
  loginOpen: boolean;
  pendingAction: (() => void) | null;
  emergency: Incident | null; // newest critical incident to surface in the overlay
  incidentsVersion: number; // bump to make pages refetch incident lists
  buildings: BuildingSummary[];
  buildingId: number | null; // building selected in the UI
  advVersion: number; // bump on evacuation / emergency-notification / model changes
  soundEnabled: boolean;
  toggleSound: () => void;
  loadBuildings: () => Promise<void>;
  selectBuilding: (id: number) => void;
  bumpAdv: () => void;
  applyTick: (m: TickMessage) => void;
  pushEvents: (items: EventItem[]) => void;
  pushNotification: (n: NotificationItem) => void;
  onIncident: (i: Incident) => void;
  setConn: (c: Conn) => void;
  loadInitial: () => Promise<void>;
  loadNotifications: () => Promise<void>;
  markAllRead: () => Promise<void>;
  login: (u: string, p: string) => Promise<void>;
  logout: () => void;
  requireAuth: (action: () => void) => void;
  closeLogin: () => void;
  dismissEmergency: () => void;
}

export const useStore = create<State>((set, get) => ({
  rooms: [],
  summary: null,
  simulation: null,
  lastTick: null,
  events: [],
  notifications: [],
  unread: 0,
  conn: 'connecting',
  user: null,
  loginOpen: false,
  pendingAction: null,
  emergency: null,
  incidentsVersion: 0,
  buildings: [],
  buildingId: (() => {
    try {
      return Number(localStorage.getItem(BKEY)) || null;
    } catch {
      return null;
    }
  })(),
  advVersion: 0,
  soundEnabled: isSoundEnabled(),

  toggleSound: () => {
    const next = !get().soundEnabled;
    setSoundEnabled(next);
    set({ soundEnabled: next });
    if (next) {
      unlockAudio();
      playAlert('info', true);
    }
  },

  loadBuildings: async () => {
    try {
      const list = await api<BuildingSummary[]>('/api/buildings');
      const cur = get().buildingId;
      set({ buildings: list, buildingId: list.some((b) => b.id === cur) ? cur : list[0]?.id ?? null });
    } catch {
      /* ignore */
    }
  },

  selectBuilding: (id) => {
    try {
      localStorage.setItem(BKEY, String(id));
    } catch {
      /* ignore */
    }
    set({ buildingId: id });
  },

  bumpAdv: () => set((s) => ({ advVersion: s.advVersion + 1 })),

  applyTick: (m) => {
    const prevStatus = get().summary?.system_status;
    const nextStatus = m.summary?.system_status;
    if (prevStatus && nextStatus && prevStatus !== nextStatus) {
      if (nextStatus === 'EMERGENCY') playAlert('critical');
      else if (nextStatus === 'WARNING' && prevStatus === 'NORMAL') playAlert('warning');
    }
    set((s) => ({
      rooms: m.rooms,
      summary: { ...(s.summary ?? {}), ...m.summary },
      simulation: m.simulation,
      lastTick: m.ts,
    }));
  },

  pushEvents: (items) =>
    set((s) => {
      const known = new Set(s.events.map((e) => e.id));
      const fresh = items.filter((e) => !known.has(e.id));
      if (!fresh.length) return {};
      return { events: [...fresh.reverse(), ...s.events].slice(0, 120) };
    }),

  pushNotification: (n) => {
    if (!get().notifications.some((x) => x.id === n.id) && !n.is_read) {
      if (n.severity === 'CRITICAL' || n.category === 'critical') playAlert('critical');
      else if (n.severity === 'WARNING' || n.category === 'warning') playAlert('warning');
      else playAlert('info');
    }
    set((s) => {
      if (s.notifications.some((x) => x.id === n.id)) return {};
      return { notifications: [n, ...s.notifications].slice(0, 100), unread: s.unread + (n.is_read ? 0 : 1) };
    });
  },

  onIncident: (i) => {
    const isFresh = Date.now() - new Date(i.timestamp).getTime() < 15000;
    if (i.status === 'ACTIVE' && isFresh) {
      if (i.severity === 'CRITICAL') playAlert('critical');
      else if (i.severity === 'WARNING') playAlert('warning');
    }
    set((s) => {
      const isNewCritical =
        i.severity === 'CRITICAL' && i.status === 'ACTIVE' && (!s.emergency || s.emergency.id !== i.id) && isFresh;
      return {
        incidentsVersion: s.incidentsVersion + 1,
        emergency: isNewCritical ? i : s.emergency && s.emergency.id === i.id ? (i.status === 'ACTIVE' ? i : null) : s.emergency,
      };
    });
  },

  setConn: (conn) => set({ conn }),

  loadInitial: async () => {
    const token = getToken();
    if (token && !get().user) {
      try {
        set({ user: await api<User>('/api/auth/me') });
      } catch {
        setToken(null);
      }
    }
    try {
      const [state, events] = await Promise.all([api<TickMessage>('/api/state'), api<EventItem[]>('/api/activity?limit=60')]);
      get().applyTick(state);
      set({ events });
    } catch {
      /* backend not reachable yet - websocket/polling will retry */
    }
    await get().loadBuildings();
    await get().loadNotifications();
    try {
      const summary = await api<Summary>('/api/dashboard/summary');
      set((s) => ({ summary: { ...(s.summary ?? {}), ...summary } }));
    } catch {
      /* ignore */
    }
  },

  loadNotifications: async () => {
    try {
      const r = await api<{ items: NotificationItem[]; unread: number }>('/api/notifications?limit=60');
      set({ notifications: r.items, unread: r.unread });
    } catch {
      /* ignore */
    }
  },

  markAllRead: async () => {
    if (!get().user) {
      get().requireAuth(() => get().markAllRead());
      return;
    }
    await api('/api/notifications/read-all', { method: 'POST' });
    set((s) => ({ unread: 0, notifications: s.notifications.map((n) => ({ ...n, is_read: true })) }));
  },

  login: async (username, password) => {
    const r = await api<{ access_token: string; user: User }>('/api/auth/login', {
      method: 'POST',
      json: { username, password },
    });
    setToken(r.access_token);
    const action = get().pendingAction;
    set({ user: r.user, loginOpen: false, pendingAction: null });
    action?.();
  },

  logout: () => {
    setToken(null);
    set({ user: null });
  },

  requireAuth: (action) => {
    if (get().user) action();
    else set({ loginOpen: true, pendingAction: action });
  },

  closeLogin: () => set({ loginOpen: false, pendingAction: null }),
  dismissEmergency: () => {
    stopAlarmLoop();
    set({ emergency: null });
  },
}));

export const roleAtLeast = (user: User | null, role: 'VIEWER' | 'OPERATOR' | 'ADMIN') => {
  const lvl = { VIEWER: 1, OPERATOR: 2, ADMIN: 3 } as const;
  return !!user && lvl[user.role] >= lvl[role];
};
