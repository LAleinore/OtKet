/**
 * Web Audio API alert synthesizer for FireGuard 360.
 * Generates fire alarm, warning, and notification tones with zero external audio files.
 * Safe in headless/jsdom test environments (no-ops when AudioContext is unavailable).
 */

export type AlertTone = 'critical' | 'warning' | 'info';

const SOUND_KEY = 'fg360.sound';

let ctx: AudioContext | null = null;
let lastPlayedAt = 0;
let alarmTimer: number | null = null;

function getAudioContext(): AudioContext | null {
  if (typeof window === 'undefined') return null;
  const Ctor =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  if (!ctx) {
    try {
      ctx = new Ctor();
    } catch {
      return null;
    }
  }
  if (ctx.state === 'suspended') {
    ctx.resume().catch(() => undefined);
  }
  return ctx;
}

export function isSoundEnabled(): boolean {
  try {
    const raw = localStorage.getItem(SOUND_KEY);
    return raw === null ? true : raw === '1';
  } catch {
    return true;
  }
}

export function setSoundEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(SOUND_KEY, enabled ? '1' : '0');
  } catch {
    /* storage unavailable */
  }
  if (!enabled) stopAlarmLoop();
}

/** Call on the first user gesture so browsers allow audio playback for later alerts. */
export function unlockAudio(): void {
  const ac = getAudioContext();
  if (!ac) return;
  if (ac.state === 'suspended') {
    ac.resume().catch(() => undefined);
  }
}

function scheduleTone(
  ac: AudioContext,
  freq: number,
  startOffset: number,
  duration: number,
  volume: number,
  type: OscillatorType = 'sine',
) {
  const now = ac.currentTime + startOffset;
  const osc = ac.createOscillator();
  const gain = ac.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, now);

  gain.gain.setValueAtTime(0.0001, now);
  gain.gain.exponentialRampToValueAtTime(volume, now + 0.015);
  gain.gain.setValueAtTime(volume, now + Math.max(0.02, duration - 0.03));
  gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);

  osc.connect(gain);
  gain.connect(ac.destination);
  osc.start(now);
  osc.stop(now + duration + 0.02);
}

/**
 * Play a synthesized alert sound if sound is enabled.
 * Uses a short cooldown so bursts of events don't overlap.
 */
export function playAlert(level: AlertTone, force = false): void {
  if (!force && !isSoundEnabled()) return;
  const nowMs = Date.now();
  const cooldown = level === 'critical' ? 1200 : 1800;
  if (!force && nowMs - lastPlayedAt < cooldown) return;

  const ac = getAudioContext();
  if (!ac) return;
  lastPlayedAt = nowMs;

  if (level === 'critical') {
    // Three-pulse high-contrast fire alarm (two-tone siren burst)
    for (let i = 0; i < 3; i++) {
      const base = i * 0.42;
      scheduleTone(ac, 920, base, 0.18, 0.24, 'sawtooth');
      scheduleTone(ac, 680, base + 0.19, 0.18, 0.22, 'sawtooth');
    }
  } else if (level === 'warning') {
    // Double attention beep
    scheduleTone(ac, 700, 0, 0.14, 0.16, 'triangle');
    scheduleTone(ac, 560, 0.18, 0.18, 0.16, 'triangle');
  } else {
    // Crisp notification chime
    scheduleTone(ac, 784, 0, 0.09, 0.11, 'sine');
    scheduleTone(ac, 1046, 0.1, 0.13, 0.11, 'sine');
  }
}

/** Repeat the critical fire siren every 4 seconds while an emergency overlay is open. */
export function startAlarmLoop(): void {
  if (typeof window === 'undefined' || !isSoundEnabled()) return;
  if (alarmTimer !== null) return;
  playAlert('critical');
  alarmTimer = window.setInterval(() => {
    if (!isSoundEnabled()) {
      stopAlarmLoop();
      return;
    }
    playAlert('critical', true);
  }, 4000);
}

export function stopAlarmLoop(): void {
  if (alarmTimer !== null) {
    window.clearInterval(alarmTimer);
    alarmTimer = null;
  }
}
