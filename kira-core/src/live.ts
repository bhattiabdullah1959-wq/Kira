/**
 * Live backend.
 *
 * Two connections, on purpose:
 *   - Home Assistant over its WebSocket API: device truth, service calls,
 *     area/entity registries. The panel reads HA directly rather than proxying
 *     everything through the bridge, so a bridge restart does not blank the
 *     house panel.
 *   - The KIRA bridge over its WebSocket: pipeline stages, transcript, camera
 *     alerts, system health. The bridge is the only component that sees every
 *     turn from both engines.
 *
 * If either drops, the panel keeps rendering the last state and says so in the
 * transcript header. It never invents data.
 */

import {
  callService as haCallService,
  createConnection,
  createLongLivedTokenAuth,
  subscribeEntities,
  type Connection,
  type HassEntities,
} from 'home-assistant-js-websocket';

import type { KiraConfig } from './config';
import type {
  Area,
  Backend,
  BackendEvent,
  CameraEvent,
  HaState,
  KiraCommandResult,
  KiraStatus,
  OrbState,
  ScreenLookResult,
  TranscriptLine,
} from './types';

type Listener = (event: BackendEvent) => void;

interface RegistryEntity {
  entity_id: string;
  area_id?: string | null;
  device_id?: string | null;
}

interface RegistryDevice {
  id: string;
  area_id?: string | null;
}

function toWs(url: string): string {
  return url.replace(/^http/, 'ws');
}

export class LiveBackend implements Backend {
  readonly mock = false;
  states: Record<string, HaState> = {};
  areas: Area[] = [];
  entityAreas: Record<string, string> = {};
  status: KiraStatus | null = null;
  transcript: TranscriptLine[] = [];
  cameraEvents: CameraEvent[] = [];

  private conn: Connection | null = null;
  private unsubscribeEntities: (() => void) | null = null;
  private ws: WebSocket | null = null;
  private listeners = new Set<Listener>();
  private retry = 0;
  private reconnectTimer: number | null = null;
  private frameCache = new Map<string, { url: string; at: number }>();
  private closed = false;

  constructor(private readonly config: KiraConfig) {}

  // ------------------------------------------------------------------ connect
  async connect(): Promise<void> {
    const auth = createLongLivedTokenAuth(this.config.haUrl, this.config.haToken);
    this.conn = await createConnection({ auth });

    this.unsubscribeEntities = subscribeEntities(this.conn, (entities: HassEntities) => {
      this.states = entities as unknown as Record<string, HaState>;
      this.emit({ type: 'states' });
    });

    await this.loadRegistries();
    this.openBridge();
  }

  disconnect(): void {
    this.closed = true;
    if (this.reconnectTimer !== null) window.clearTimeout(this.reconnectTimer);
    this.unsubscribeEntities?.();
    try {
      this.conn?.close();
    } catch {
      /* already closed */
    }
    this.ws?.close();
    this.frameCache.forEach((entry) => URL.revokeObjectURL(entry.url));
    this.frameCache.clear();
    this.listeners.clear();
  }

  on(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private emit(event: BackendEvent): void {
    this.listeners.forEach((listener) => listener(event));
  }

  // ------------------------------------------------------------------ areas
  private async loadRegistries(): Promise<void> {
    if (!this.conn) return;
    try {
      const [areas, entities, devices] = await Promise.all([
        this.conn.sendMessagePromise<Area[]>({ type: 'config/area_registry/list' }),
        this.conn.sendMessagePromise<RegistryEntity[]>({ type: 'config/entity_registry/list' }),
        this.conn.sendMessagePromise<RegistryDevice[]>({ type: 'config/device_registry/list' }),
      ]);
      this.areas = areas
        .map((area) => ({ area_id: area.area_id, name: area.name }))
        .sort((a, b) => a.name.localeCompare(b.name));
      const deviceArea = new Map(devices.map((device) => [device.id, device.area_id || '']));
      this.entityAreas = {};
      for (const entity of entities) {
        const area = entity.area_id || (entity.device_id ? deviceArea.get(entity.device_id) : '') || '';
        if (area) this.entityAreas[entity.entity_id] = area;
      }
      this.emit({ type: 'states' });
    } catch (error) {
      // A non-admin token cannot read the registries. Fall back to one "All"
      // group rather than an empty house panel.
      console.info('[kira] area registry unavailable, falling back to a single room', error);
      this.areas = [];
      this.entityAreas = {};
    }
  }

  // ---------------------------------------------------------------- bridge
  private openBridge(): void {
    if (this.closed) return;
    const url = `${toWs(this.config.bridgeUrl)}/ws?token=${encodeURIComponent(this.config.bridgeToken)}`;
    const ws = new WebSocket(url);
    this.ws = ws;

    ws.onopen = () => {
      this.retry = 0;
      this.emit({ type: 'link', connected: true, mock: false });
      void this.loadHistory();
    };

    ws.onmessage = (message) => {
      let payload: Record<string, unknown>;
      try {
        payload = JSON.parse(String(message.data)) as Record<string, unknown>;
      } catch {
        return;
      }
      this.handleBridge(payload);
    };

    ws.onclose = () => {
      this.emit({ type: 'link', connected: false, mock: false });
      this.scheduleReconnect();
    };

    ws.onerror = () => ws.close();
  }

  private scheduleReconnect(): void {
    if (this.closed) return;
    this.retry = Math.min(this.retry + 1, 6);
    const delay = [1000, 2000, 5000, 10_000, 20_000, 30_000][this.retry - 1] ?? 30_000;
    this.reconnectTimer = window.setTimeout(() => this.openBridge(), delay);
  }

  /** Seed a freshly opened panel with the transcript and alerts the bridge has. */
  private async loadHistory(): Promise<void> {
    try {
      const resp = await fetch(`${this.config.bridgeUrl}/api/state`, {
        headers: { Authorization: `Bearer ${this.config.bridgeToken}` },
        signal: AbortSignal.timeout(8000),
      });
      if (!resp.ok) return;
      const data = (await resp.json()) as {
        transcript?: TranscriptLine[];
        camera_events?: Record<string, unknown>[];
      };
      if (Array.isArray(data.transcript)) {
        const history = data.transcript.slice(-40).map((line) => ({
          ...line,
          created_at: line.created_at ?? new Date().toISOString(),
        }));
        // Do not let an older snapshot replace lines that arrived live meanwhile.
        if (history.length >= this.transcript.length) {
          this.transcript = history;
          this.emit({ type: 'transcript' });
        }
      }
      if (Array.isArray(data.camera_events) && this.cameraEvents.length === 0) {
        this.cameraEvents = data.camera_events.slice(0, 10).map((row) => ({
          id: String(row.id ?? ''),
          camera: String(row.camera ?? ''),
          description: (row.description as string | null) ?? null,
          spoken_to: (row.spoken_to as string | null) ?? null,
          score: typeof row.score === 'number' ? row.score : null,
          zones: Array.isArray(row.zones) ? row.zones.map(String) : [],
          created_at: String(row.created_at ?? new Date().toISOString()),
        }));
        this.emit({ type: 'status' });
      }
    } catch {
      /* history is a convenience; live events still flow */
    }
  }

  private handleBridge(message: Record<string, unknown>): void {
    const type = String(message.type || '');
    switch (type) {
      case 'status':
        this.status = message as unknown as KiraStatus;
        this.emit({ type: 'status' });
        break;
      case 'transcript_cleared':
        this.transcript = [];
        this.emit({ type: 'transcript' });
        break;
      case 'transcript': {
        const user = String(message.user ?? '');
        const kira = String(message.kira ?? '');
        if (user) this.pushTranscript({ role: 'user', text: user });
        if (kira) this.pushTranscript({ role: 'kira', text: kira, engine: String(message.engine ?? '') });
        break;
      }
      case 'pipeline': {
        const stage = String(message.stage || '');
        const map: Record<string, OrbState> = {
          wake: 'wake',
          listening: 'listening',
          thinking: 'thinking',
          speaking: 'speaking',
        };
        if (map[stage]) this.emit({ type: 'orb', state: map[stage], level: Number(message.level ?? NaN) });
        break;
      }
      case 'camera_alert': {
        const event: CameraEvent = {
          id: String(message.event_id ?? ''),
          camera: String(message.camera ?? ''),
          description: (message.description as string | null) ?? null,
          spoken_to: (message.spoken_to as string | null) ?? null,
          created_at: new Date().toISOString(),
          zones: [],
        };
        this.cameraEvents = [event, ...this.cameraEvents].slice(0, 10);
        this.emit({ type: 'alert', event, spoken: String(message.spoken ?? '') });
        this.emit({ type: 'status' });
        break;
      }
      case 'brain':
        if (this.status) {
          this.status.brain = {
            mode: String(message.mode ?? 'local'),
            remote_endpoint: String(message.endpoint ?? ''),
          };
          this.emit({ type: 'status' });
        }
        break;
      default:
        // Net, web, social, music and library events belong to the optional
        // layer panels. Forward them untouched; the house panel ignores them.
        this.emit({ type: 'layer', payload: message });
        break;
    }
  }

  private pushTranscript(line: TranscriptLine): void {
    this.transcript = [...this.transcript, { ...line, created_at: line.created_at ?? new Date().toISOString() }].slice(-40);
    this.emit({ type: 'transcript' });
  }

  // ------------------------------------------------------------------ actions
  async callService(domain: string, service: string, data: Record<string, unknown>): Promise<void> {
    if (!this.conn) throw new Error('not connected to Home Assistant');
    await haCallService(this.conn, domain, service, data);
  }

  async clearTranscript(): Promise<boolean> {
    try {
      const resp = await fetch(`${this.config.bridgeUrl}/api/transcript`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${this.config.bridgeToken}` },
        signal: AbortSignal.timeout(10_000),
      });
      if (!resp.ok) return false;
      this.transcript = [];
      this.emit({ type: 'transcript' });
      return true;
    } catch {
      return false;
    }
  }

  async command(text: string): Promise<KiraCommandResult | null> {
    this.emit({ type: 'orb', state: 'thinking' });
    try {
      const resp = await fetch(`${this.config.bridgeUrl}/api/command`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${this.config.bridgeToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ text, satellite_id: 'dashboard' }),
        signal: AbortSignal.timeout(45_000),
      });
      if (!resp.ok) throw new Error(`bridge ${resp.status}`);
      const result = (await resp.json()) as KiraCommandResult;
      // The bridge publishes the transcript event over /ws for every handled
      // turn; pushing it here too showed each line twice.
      this.emit({ type: 'orb', state: 'speaking' });
      return result;
    } catch (error) {
      console.warn('[kira] command failed', error);
      this.pushTranscript({
        role: 'system',
        text: 'The bridge did not answer. Home Assistant controls still work.',
      });
      this.emit({ type: 'orb', state: 'alert' });
      return null;
    }
  }

  async screenLook(image: string, speak = true): Promise<ScreenLookResult | null> {
    this.emit({ type: 'orb', state: 'thinking' });
    try {
      const resp = await fetch(`${this.config.bridgeUrl}/api/vision/screen`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${this.config.bridgeToken}`,
          'Content-Type': 'application/json',
        },
        // The room this panel is in, so the answer is spoken there.
        body: JSON.stringify({ image, speak, room: this.config.room || undefined }),
        signal: AbortSignal.timeout(60_000),
      });
      if (!resp.ok) throw new Error(`bridge ${resp.status}`);
      const result = (await resp.json()) as ScreenLookResult;
      this.pushTranscript({ role: 'user', text: 'look at my screen' });
      this.pushTranscript({ role: 'kira', text: result.description, engine: 'vision' });
      this.emit({ type: 'orb', state: 'speaking' });
      return result;
    } catch (error) {
      console.warn('[kira] screen look failed', error);
      this.pushTranscript({ role: 'system', text: 'I could not read that screen.' });
      this.emit({ type: 'orb', state: 'alert' });
      return null;
    }
  }

  // ------------------------------------------------------------------ frames
  private async fetchFrame(path: string): Promise<string | null> {
    const cached = this.frameCache.get(path);
    if (cached && Date.now() - cached.at < 4000) return cached.url;
    try {
      const resp = await fetch(`${this.config.bridgeUrl}${path}`, {
        headers: { Authorization: `Bearer ${this.config.bridgeToken}` },
        signal: AbortSignal.timeout(8000),
      });
      if (!resp.ok) return null;
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      if (cached) URL.revokeObjectURL(cached.url);
      this.frameCache.set(path, { url, at: Date.now() });
      return url;
    } catch {
      return null;
    }
  }

  cameraFrame(camera: string): Promise<string | null> {
    return this.fetchFrame(`/api/cameras/${encodeURIComponent(camera)}/latest.jpg`);
  }

  eventFrame(eventId: string): Promise<string | null> {
    return this.fetchFrame(`/api/cameras/events/${encodeURIComponent(eventId)}/snapshot.jpg`);
  }
}
