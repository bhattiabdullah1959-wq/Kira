/** Shared shapes for the panel. Mirrors the bridge's JSON and HA's state model. */

export type OrbState = 'idle' | 'wake' | 'listening' | 'thinking' | 'speaking' | 'alert';

export interface HaState {
  entity_id: string;
  state: string;
  attributes: Record<string, unknown>;
  last_changed?: string;
}

export interface Area {
  area_id: string;
  name: string;
}

export interface Satellite {
  entity_id: string;
  name: string;
  state: string;
  area?: string | null;
}

export interface CameraEvent {
  id: string;
  camera: string;
  description?: string | null;
  spoken_to?: string | null;
  score?: number | null;
  zones?: string[];
  created_at: string;
}

export interface TranscriptLine {
  role: 'user' | 'kira' | 'system';
  text: string;
  engine?: string | null;
  created_at?: string;
}

export interface KiraStatus {
  host?: {
    cpu_percent: number | null;
    load_1m: number | null;
    cpu_count: number | null;
    mem_total_mb: number | null;
    mem_available_mb: number | null;
    cpu_temp_c: number | null;
    uptime_s: number | null;
  };
  gpu?: {
    present: boolean;
    busy_percent: number | null;
    temp_c: number | null;
    vram_used_mb: number | null;
    vram_total_mb: number | null;
    name: string | null;
  };
  ollama?: {
    models: { name: string | null; size_mb: number | null; vram_mb: number | null; context: number | null }[];
    brain_loaded: boolean;
    brain_model: string;
    vision_model: string;
  };
  hermes?: { up: boolean; model: string | null };
  services?: Record<string, boolean | null>;
  cameras?: string[];
  satellites?: Satellite[];
  brain?: { mode: string; remote_endpoint: string };
  quiet_hours?: string;
}

export interface KiraCommandResult {
  text: string;
  engine: string;
  intent?: string | null;
  latency_ms?: number;
  fallback_reason?: string | null;
}

/** What the bridge answers when the panel shares one frame of a screen. */
export interface ScreenLookResult {
  description: string;
  spoken: string;
  spoken_to: string | null;
  model?: string;
  at?: string;
}

export type BackendEvent =
  | { type: 'states' }
  | { type: 'status' }
  | { type: 'transcript' }
  | { type: 'alert'; event: CameraEvent; spoken?: string }
  | { type: 'orb'; state: OrbState; level?: number }
  | { type: 'link'; connected: boolean; mock: boolean }
  /** Optional layers (net, web, social, music, library) pass through verbatim. */
  | { type: 'layer'; payload: Record<string, unknown> };

/** What the UI needs; implemented once for the real stack and once for tests. */
export interface Backend {
  readonly mock: boolean;
  readonly states: Record<string, HaState>;
  readonly areas: Area[];
  /** entity_id -> area_id, from the HA registries. May be empty (non-admin token). */
  readonly entityAreas: Record<string, string>;
  readonly status: KiraStatus | null;
  readonly transcript: TranscriptLine[];
  readonly cameraEvents: CameraEvent[];
  connect(): Promise<void>;
  disconnect(): void;
  on(listener: (event: BackendEvent) => void): () => void;
  callService(domain: string, service: string, data: Record<string, unknown>): Promise<void>;
  command(text: string): Promise<KiraCommandResult | null>;
  /** Delete the local transcript; false when the bridge refused or was absent. */
  clearTranscript(): Promise<boolean>;
  /** Object URL for a camera frame, or null when Frigate has none. */
  cameraFrame(camera: string): Promise<string | null>;
  eventFrame(eventId: string): Promise<string | null>;
  /**
   * Send one screenshot (a data URL) to the local vision model.
   * Resolves to the description, or null when the bridge could not answer.
   * The image itself is never stored.
   */
  screenLook(image: string, speak?: boolean): Promise<ScreenLookResult | null>;
}
