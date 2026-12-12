/**
 * Mock backend.
 *
 * Used when there is no `config.json` (plain `vite dev`, a tablet that has not
 * been pointed at the house yet) and by the Playwright suite, so the panel can
 * be rendered and inspected with no Home Assistant, no bridge and no network.
 *
 * It is labelled as a mock in the UI. It never pretends to be live data.
 */

import type {
  Area,
  Backend,
  BackendEvent,
  CameraEvent,
  HaState,
  KiraCommandResult,
  KiraStatus,
  ScreenLookResult,
  TranscriptLine,
} from './types';

type Listener = (event: BackendEvent) => void;
const now = (offsetMinutes = 0) => new Date(Date.now() - offsetMinutes * 60_000).toISOString();

function state(entityId: string, value: string, attributes: Record<string, unknown> = {}): HaState {
  return { entity_id: entityId, state: value, attributes, last_changed: now() };
}

const AREAS: Area[] = [
  { area_id: 'kitchen', name: 'Kitchen' },
  { area_id: 'living_room', name: 'Living room' },
  { area_id: 'hall', name: 'Hall' },
  { area_id: 'bedroom', name: 'Bedroom' },
  { area_id: 'office', name: 'Office' },
];

function seedStates(): Record<string, HaState> {
  const states: HaState[] = [
    state('light.kitchen_ceiling', 'on', { friendly_name: 'Kitchen ceiling', brightness: 180, area_id: 'kitchen' }),
    state('light.kitchen_counter', 'off', { friendly_name: 'Counter lights', area_id: 'kitchen' }),
    state('light.living_room', 'on', { friendly_name: 'Living room', brightness: 60, area_id: 'living_room' }),
    state('light.hall', 'off', { friendly_name: 'Hall light', area_id: 'hall' }),
    state('light.bedroom_ceiling', 'off', { friendly_name: 'Bedroom ceiling', area_id: 'bedroom' }),
    state('light.office_desk', 'on', { friendly_name: 'Desk lamp', area_id: 'office' }),
    state('switch.coffee_machine', 'off', { friendly_name: 'Coffee machine', area_id: 'kitchen' }),
    state('switch.porch_light', 'on', { friendly_name: 'Porch light', area_id: 'hall' }),
    state('scene.movie_night', 'unknown', { friendly_name: 'Movie night' }),
    state('scene.good_night', 'unknown', { friendly_name: 'Good night' }),
    state('scene.cosy', 'unknown', { friendly_name: 'Cosy' }),
    state('weather.home', 'partlycloudy', { friendly_name: 'Home', temperature: 11, unit_of_measurement: '°C' }),
    state('timer.kitchen', 'active', {
      friendly_name: 'Kitchen timer',
      duration: '0:10:00',
      remaining: '0:04:12',
      finishes_at: new Date(Date.now() + 252_000).toISOString(),
    }),
    state('timer.bedroom', 'idle', { friendly_name: 'Bedroom timer', duration: '0:05:00' }),
    state('todo.shopping_list', '2', {
      friendly_name: 'Shopping list',
      items: [
        { uid: '1', summary: 'Oat milk', status: 'needs_action' },
        { uid: '2', summary: 'Coffee beans', status: 'needs_action' },
        { uid: '3', summary: 'Bin bags', status: 'completed' },
      ],
    }),
    state('todo.kira_todo', '1', {
      friendly_name: 'To-do',
      items: [{ uid: '4', summary: 'Recharge the drill', status: 'needs_action' }],
    }),
    state('input_datetime.kira_alarm_weekday', '06:45:00', { friendly_name: 'Weekday alarm' }),
    state('input_boolean.kira_quiet_hours', 'off', { friendly_name: 'Quiet hours' }),
    state('input_boolean.kira_dnd_kitchen', 'off', { friendly_name: 'Kitchen announcements muted' }),
    state('input_boolean.kira_dnd_living_room', 'off', { friendly_name: 'Living room announcements muted' }),
    state('input_boolean.kira_dnd_hall', 'off', { friendly_name: 'Hall announcements muted' }),
    state('input_boolean.kira_dnd_bedroom', 'off', { friendly_name: 'Bedroom announcements muted' }),
    state('input_boolean.kira_dnd_office', 'off', { friendly_name: 'Office announcements muted' }),
    state('assist_satellite.kira_kitchen', 'idle', { friendly_name: 'Kitchen satellite', area_id: 'kitchen' }),
    state('assist_satellite.kira_living_room', 'idle', { friendly_name: 'Living room satellite', area_id: 'living_room' }),
    state('assist_satellite.kira_hall', 'idle', { friendly_name: 'Hall satellite', area_id: 'hall' }),
    state('assist_satellite.kira_bedroom', 'unavailable', { friendly_name: 'Bedroom satellite', area_id: 'bedroom' }),
    state('assist_satellite.kira_office', 'idle', { friendly_name: 'Office satellite', area_id: 'office' }),
    state('media_player.living_room_tv', 'playing', {
      friendly_name: 'Living room TV',
      media_title: 'Blade Runner 2049',
      media_artist: 'Jellyfin',
      app_name: 'Jellyfin',
      volume_level: 0.35,
      media_content_type: 'movie',
      area_id: 'living_room',
    }),
    state('media_player.kitchen_speaker', 'off', { friendly_name: 'Kitchen speaker', area_id: 'kitchen' }),
  ];
  return Object.fromEntries(states.map((s) => [s.entity_id, s]));
}

function seedStatus(): KiraStatus {
  return {
    host: {
      cpu_percent: 18.4,
      load_1m: 0.94,
      cpu_count: 6,
      mem_total_mb: 32768,
      mem_available_mb: 22000,
      cpu_temp_c: 52.5,
      uptime_s: 184_320,
    },
    gpu: {
      present: true,
      busy_percent: 27,
      temp_c: 61,
      vram_used_mb: 6120,
      vram_total_mb: 12288,
      name: 'NVIDIA GeForce RTX 3060',
    },
    ollama: {
      models: [{ name: 'hermes3:8b-64k', size_mb: 4820, vram_mb: 5100, context: 65536 }],
      brain_loaded: true,
      brain_model: 'hermes3:8b-64k',
      vision_model: 'qwen2.5vl:7b',
    },
    hermes: { up: true, model: 'kira' },
    services: {
      homeassistant: true,
      hermes: true,
      ollama: true,
      whisper: true,
      piper: true,
      openwakeword: true,
      zigbee: true,
      frigate: true,
    },
    satellites: [
      { entity_id: 'assist_satellite.kira_kitchen', name: 'Kitchen satellite', state: 'idle', area: 'kitchen' },
      { entity_id: 'assist_satellite.kira_living_room', name: 'Living room satellite', state: 'idle', area: 'living_room' },
      { entity_id: 'assist_satellite.kira_hall', name: 'Hall satellite', state: 'idle', area: 'hall' },
      { entity_id: 'assist_satellite.kira_bedroom', name: 'Bedroom satellite', state: 'unavailable', area: 'bedroom' },
      { entity_id: 'assist_satellite.kira_office', name: 'Office satellite', state: 'idle', area: 'office' },
    ],
    cameras: ['front_door', 'driveway'],
    brain: { mode: 'local', remote_endpoint: '' },
    quiet_hours: '23:00-07:00',
  };
}

const CAMERA_EVENTS: CameraEvent[] = [
  {
    id: 'mock-event-1',
    camera: 'front_door',
    description: 'A person in a dark jacket carrying a cardboard box, standing on the porch.',
    spoken_to: 'assist_satellite.kira_hall',
    score: 0.91,
    zones: ['porch'],
    created_at: now(42),
  },
  {
    id: 'mock-event-0',
    camera: 'driveway',
    description: 'Someone walking a dog past the end of the drive.',
    spoken_to: null,
    score: 0.74,
    zones: ['drive'],
    created_at: now(180),
  },
];

export class MockBackend implements Backend {
  readonly mock = true;

  /** The room the panel is in, so the mock answers the way the bridge would. */
  constructor(private readonly room = '') {}
  states: Record<string, HaState> = seedStates();
  areas: Area[] = AREAS;
  entityAreas: Record<string, string> = Object.fromEntries(
    Object.values(seedStates())
      .map((entity) => [entity.entity_id, String(entity.attributes.area_id ?? '')] as const)
      .filter(([, area]) => area),
  );
  status: KiraStatus | null = seedStatus();
  cameraEvents: CameraEvent[] = [...CAMERA_EVENTS];
  transcript: TranscriptLine[] = [
    { role: 'user', text: 'what’s the weather doing today', created_at: now(14) },
    { role: 'kira', text: 'Eleven degrees and cloudy. Rain after four, so take a coat.', engine: 'ha', created_at: now(14) },
    { role: 'user', text: 'put the kitchen timer on for ten minutes', created_at: now(9) },
    { role: 'kira', text: 'Timer, ten minutes, kitchen.', engine: 'ha', created_at: now(9) },
    { role: 'user', text: 'plan something for dinner with what we’ve got', created_at: now(3) },
    { role: 'kira', text: 'You have pasta, tinned tomatoes and the end of a parmesan. That is a decent puttanesca.', engine: 'hermes', created_at: now(3) },
  ];

  private listeners = new Set<Listener>();
  private ticker: number | null = null;

  async connect(): Promise<void> {
    this.emit({ type: 'link', connected: true, mock: true });
    this.emit({ type: 'states' });
    this.emit({ type: 'status' });
    this.emit({ type: 'transcript' });
    // A small amount of motion so the panel does not look frozen in a demo.
    this.ticker = window.setInterval(() => {
      const timer = this.states['timer.kitchen'];
      if (timer && timer.attributes.remaining) {
        const [h, m, s] = String(timer.attributes.remaining).split(':').map(Number);
        const total = Math.max(0, h * 3600 + m * 60 + s - 1);
        const pad = (n: number) => String(n).padStart(2, '0');
        timer.attributes.remaining = `${Math.floor(total / 3600)}:${pad(Math.floor((total % 3600) / 60))}:${pad(total % 60)}`;
        this.emit({ type: 'states' });
      }
    }, 1000);
  }

  disconnect(): void {
    if (this.ticker !== null) window.clearInterval(this.ticker);
    this.ticker = null;
    this.listeners.clear();
  }

  on(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private emit(event: BackendEvent): void {
    this.listeners.forEach((listener) => listener(event));
  }

  async callService(_domain: string, service: string, data: Record<string, unknown>): Promise<void> {
    const entityId = String(data.entity_id ?? '');
    const current = this.states[entityId];
    if (!current) return;
    if (service === 'toggle') {
      current.state = current.state === 'on' ? 'off' : 'on';
    } else if (service === 'turn_on') {
      current.state = 'on';
    } else if (service === 'turn_off') {
      current.state = 'off';
    }
    this.emit({ type: 'states' });
  }

  async clearTranscript(): Promise<boolean> {
    this.transcript.splice(0, this.transcript.length);
    this.emit({ type: 'transcript' });
    return true;
  }

  async command(text: string): Promise<KiraCommandResult> {
    this.transcript.push({ role: 'user', text, created_at: now() });
    this.emit({ type: 'transcript' });
    this.emit({ type: 'orb', state: 'thinking' });

    await new Promise((resolve) => window.setTimeout(resolve, 420));

    const lower = text.toLowerCase();
    let answer = 'This is the mock panel, so nothing happened in the house. Start the real stack to act on it.';
    let engine = 'mock';
    if (lower.includes('light')) {
      answer = 'Kitchen lights off.';
      engine = 'ha';
      const light = this.states['light.kitchen_ceiling'];
      if (light) light.state = 'off';
    } else if (lower.includes('timer')) {
      answer = 'Timer, five minutes.';
      engine = 'ha';
    } else if (lower.includes('who') || lower.includes('door')) {
      answer = 'A person in a dark jacket, carrying a box, was at the front door forty minutes ago.';
      engine = 'hermes';
    }

    const result: KiraCommandResult = { text: answer, engine, latency_ms: 380 };
    this.transcript.push({ role: 'kira', text: answer, engine, created_at: now() });
    this.emit({ type: 'transcript' });
    this.emit({ type: 'states' });
    this.emit({ type: 'orb', state: 'speaking' });
    return result;
  }

  async screenLook(_image: string, _speak = true): Promise<ScreenLookResult> {
    this.emit({ type: 'orb', state: 'thinking' });
    await new Promise((resolve) => window.setTimeout(resolve, 700));
    const description =
      'A browser window with the KIRA CORE panel open: the orb, the transcript and the kitchen light. No error is visible.';
    this.transcript.push({ role: 'user', text: 'look at my screen', created_at: now() });
    this.transcript.push({ role: 'kira', text: description, engine: 'vision', created_at: now() });
    this.emit({ type: 'transcript' });
    this.emit({ type: 'orb', state: 'speaking' });
    return {
      description,
      spoken: 'The KIRA CORE panel is open in a browser window.',
      spoken_to: this.room ? `assist_satellite.kira_${this.room}` : 'assist_satellite.kira_hall',
      at: now(),
    };
  }

  async cameraFrame(_camera: string): Promise<string | null> {
    return null; // no images in mock mode; the tile renders its own placeholder
  }

  async eventFrame(_eventId: string): Promise<string | null> {
    return null;
  }
}
