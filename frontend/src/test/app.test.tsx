import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { useStore } from '../hooks/useStore';
import type { Incident } from '../types';
import fixtures from './fixtures.json';

// Fixtures were captured from a local backend run (simulated data).
const fx = fixtures as unknown as Record<string, unknown> & { _meta: { server_room_id: number } };

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

// Minimal shapes for the advanced endpoints (simulated data).
const policy = { auto_staff_alert: true, staff_groups: ['SECURITY'], staff_channels: ['sms'], anomaly_staff_notice: true, auto_evacuation_enabled: false, procedure_reference: '', auto_evacuation_approved_by: null, auto_evacuation_approved_at: null, evacuation_channels: ['sms'], rate_limit_per_recipient: 5, rate_limit_window_minutes: 10 };
const emergencyStatus = {
  building: { id: 1, name: 'FireGuard Business Center', routable: true },
  emergency_status: 'UNVERIFIED_ALERT',
  verification: 'Verified = confirmed by the rule engine or an operator.',
  incidents: [{ ...(fx['/api/incidents'] as Incident[])[0], severity: 'CRITICAL', verified: false, verified_by: null, verified_at: null, building_id: 1 }],
  affected_rooms: [], affected_floors: [1], summary: {},
  evacuation: { blocked_edges: 0, caution_edges: 0, danger_rooms: [], caution_rooms: [], exits: [{ id: 1, label: 'East exit', floor_number: 1 }] },
  recipients: { total: 24, consent_granted: 20 }, notifications: [], policy,
  providers: { sms: { provider: 'simulated', live: false, note: 'Simulation mode' }, push: 'simulated', email_live: false },
  timeline: [],
};
const alertPreview = {
  building: { id: 1, name: 'FireGuard Business Center' }, incident: null, message_type: 'fire_emergency', level: 'EVACUATION_COMMAND',
  floors: [], groups: 'all', channels: ['sms'], language: 'auto', estimated_recipients: 23, by_channel: { sms: 23 }, by_location: {}, excluded: { no_consent: 2 },
  sms_preview: { ru: { text: '[DEMO] ПОЖАР. Покиньте здание.', segments: 1 } }, push_preview: {}, near_warning_preview: null,
  simulation: { channels: { sms: true }, any_simulated: true, simulated_recipients: 23, sms_provider: { provider: 'simulated', live: false, note: 'Simulation mode' } },
  duplicate_of: null, recipients_sample: [],
};

const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const url = new URL(String(input), 'http://localhost');
  const method = (init?.method ?? 'GET').toUpperCase();
  if (url.pathname.endsWith('/emergency/preview')) return jsonResponse(alertPreview);
  if (url.pathname.endsWith('/emergency/activate')) return jsonResponse({ id: 7, recipient_count: 23, is_simulated: true });
  if (method !== 'GET') return jsonResponse({ ok: true });
  if (url.pathname.endsWith('/emergency/status')) return jsonResponse(emergencyStatus);
  if (url.pathname === '/api/notifications') return jsonResponse({ items: [], unread: 0 });
  if (url.pathname in fx) return jsonResponse(fx[url.pathname]);
  if (url.pathname.startsWith('/api/rooms/')) return jsonResponse(fx[`/api/rooms/${fx._meta.server_room_id}`]);
  if (url.pathname.startsWith('/api/incidents/')) return jsonResponse((fx['/api/incidents'] as Incident[])[0]);
  return jsonResponse([]);
});

class FakeWebSocket {
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  readyState = 0;
  send() {}
  close() {}
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock);
  vi.stubGlobal('WebSocket', FakeWebSocket);
  fetchMock.mockClear();
  localStorage.clear();
  useStore.setState({ user: null, emergency: null, rooms: [], loginOpen: false, pendingAction: null });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('FireGuard 360 UI', () => {
  it('renders the shell with all eight pages in the navigation', async () => {
    renderAt('/');
    for (const label of ['Overview', 'Building Monitoring', 'AI Intelligence Center', 'Sensors', 'Emergency Center',
      'Incident History', 'Analytics & Reports', 'Settings']) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    }
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/state', expect.anything()));
  });

  it('lets the user select a room on the building model and shows its sensor data', async () => {
    renderAt('/building');
    const room = await screen.findByTestId('room-F1-R03');
    fireEvent.click(room);
    const detail = await screen.findByTestId('room-detail');
    expect(within(detail).getByText('Server Room')).toBeInTheDocument();
    expect(within(detail).getByText('TMP-F1-R03')).toBeInTheDocument();
    expect(within(detail).getByText('SMK-F1-R03')).toBeInTheDocument();
  });

  it('shows AI results and real model metrics in the AI Intelligence Center', async () => {
    renderAt('/ai');
    const cv = ((fx['/api/ai/metrics'] as { classifier: { cv_accuracy_mean: number } }).classifier.cv_accuracy_mean * 100).toFixed(2);
    // Metrics shown come from the training metadata (held-out split), not hardcoded values.
    await waitFor(() => expect(screen.getByText(new RegExp(`5-fold CV accuracy ${cv.replace('.', '\\.')}`))).toBeInTheDocument());
    expect(screen.getAllByText(/Random Forest/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Isolation Forest/i).length).toBeGreaterThan(0);
  });

  it('lists active emergency alerts in the Emergency Center', async () => {
    renderAt('/emergency');
    const list = await screen.findByTestId('active-alerts');
    const first = (fx['/api/incidents'] as Incident[])[0];
    await waitFor(() => expect(within(list).getAllByText(first.title).length).toBeGreaterThan(0));
  });

  it('shows the emergency overlay when a new critical incident arrives', async () => {
    renderAt('/');
    const inc = { ...(fx['/api/incidents'] as Incident[]).find((i) => i.severity === 'CRITICAL')!, status: 'ACTIVE', timestamp: new Date().toISOString() } as Incident;
    act(() => useStore.getState().onIncident(inc));
    const overlay = await screen.findByTestId('emergency-overlay');
    expect(overlay).toHaveTextContent('EMERGENCY ALERT');
    expect(overlay).toHaveTextContent(inc.code);
  });

  it('shows emergency status and only sends an evacuation alert after typing EVACUATE (admin)', async () => {
    useStore.setState({ user: { id: 1, username: 'admin', email: '', full_name: 'Admin', role: 'ADMIN' } });
    renderAt('/emergency');
    expect(await screen.findByTestId('emergency-status')).toHaveTextContent('Unverified critical alert');
    fireEvent.click(screen.getByTestId('activate-alert'));
    expect(await screen.findByTestId('estimated-recipients')).toHaveTextContent('23');
    const send = screen.getByTestId('send-alert');
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByTestId('evacuate-word'), { target: { value: 'evacuate' } });
    expect(send).not.toBeDisabled();
    fireEvent.click(send);
    await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).endsWith('/emergency/activate'))).toBe(true));
    const call = fetchMock.mock.calls.find((c) => String(c[0]).endsWith('/emergency/activate'))!;
    expect(JSON.parse(String(call[1]!.body))).toMatchObject({ confirm: true, confirmation_text: 'evacuate', message_type: 'fire_emergency' });
  });

  it('does not let an operator activate a mass evacuation alert', async () => {
    useStore.setState({ user: { id: 2, username: 'operator', email: '', full_name: 'Operator', role: 'OPERATOR' } });
    renderAt('/emergency');
    fireEvent.click(await screen.findByTestId('activate-alert'));
    await screen.findByTestId('alert-preview');
    expect(screen.queryByTestId('send-alert')).toBeNull();
    expect(screen.getByText(/Only an administrator can activate/)).toBeInTheDocument();
  });

  it('asks for login before running a simulation, then calls the API', async () => {
    renderAt('/emergency');
    const btn = await screen.findByTestId('simulate-fire');
    await waitFor(() => expect(btn).not.toBeDisabled());
    fireEvent.click(btn);
    expect(useStore.getState().loginOpen).toBe(true);
    expect(fetchMock).not.toHaveBeenCalledWith('/api/simulation/start', expect.anything());

    act(() => useStore.setState({
      loginOpen: false,
      user: { id: 2, username: 'operator', email: '', full_name: 'Operator', role: 'OPERATOR' },
    }));
    fireEvent.click(btn);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/simulation/start', expect.objectContaining({ method: 'POST' })));
    const call = fetchMock.mock.calls.find((c) => c[0] === '/api/simulation/start')!;
    expect(JSON.parse(String(call[1]!.body))).toMatchObject({ scenario: 'combined_fire' });
  });
});
