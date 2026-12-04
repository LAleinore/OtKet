import { useEffect } from 'react';
import { api, wsUrl } from '../services/api';
import type { TickMessage } from '../types';
import { useStore } from './useStore';

/**
 * Live connection: WebSocket with exponential-backoff reconnection.
 * While the socket is down, falls back to polling /api/state every 3 s.
 */
export function useRealtime() {
  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry = 0;
    let reconnectTimer: number | undefined;
    let pollTimer: number | undefined;
    let pingTimer: number | undefined;
    const st = useStore.getState;

    const startPolling = () => {
      if (pollTimer) return;
      st().setConn('polling');
      const poll = async () => {
        try {
          const s = await api<TickMessage>('/api/state');
          st().applyTick(s);
          const ev = await api<import('../types').EventItem[]>('/api/activity?limit=20');
          st().pushEvents([...ev].reverse());
        } catch {
          st().setConn('offline');
        }
      };
      poll();
      pollTimer = window.setInterval(poll, 3000);
    };
    const stopPolling = () => {
      if (pollTimer) window.clearInterval(pollTimer);
      pollTimer = undefined;
    };

    const connect = () => {
      if (closed) return;
      try {
        ws = new WebSocket(wsUrl());
      } catch {
        startPolling();
        scheduleReconnect();
        return;
      }
      ws.onopen = () => {
        retry = 0;
        stopPolling();
        st().setConn('live');
        st().loadNotifications();
        pingTimer = window.setInterval(() => ws?.readyState === 1 && ws.send('ping'), 20000);
      };
      ws.onmessage = (e) => {
        let m: any;
        try {
          m = JSON.parse(e.data);
        } catch {
          return;
        }
        switch (m.type) {
          case 'tick':
            st().applyTick(m);
            break;
          case 'events':
            st().pushEvents(m.items);
            break;
          case 'notification':
            st().pushNotification(m.item);
            break;
          case 'incident':
            st().onIncident(m.item);
            st().bumpAdv();
            break;
          case 'evacuation_changed':
          case 'emergency_notifications':
            st().bumpAdv();
            break;
        }
      };
      ws.onclose = () => {
        if (pingTimer) window.clearInterval(pingTimer);
        if (closed) return;
        startPolling();
        scheduleReconnect();
      };
      ws.onerror = () => ws?.close();
    };

    const scheduleReconnect = () => {
      if (closed) return;
      const delay = Math.min(15000, 1000 * 2 ** retry++);
      reconnectTimer = window.setTimeout(connect, delay);
    };

    connect();
    return () => {
      closed = true;
      stopPolling();
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      ws?.close();
    };
  }, []);
}
