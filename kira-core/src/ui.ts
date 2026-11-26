/**
 * Panel rendering.
 *
 * Plain DOM, no framework: the panel has eight panels of read-mostly state, and
 * a virtual DOM would be more code than the whole dashboard. Every render is
 * compared to the last markup for that element, so a busy Home Assistant does
 * not blow away focus or restart CSS animations.
 *
 * Behaviour lives here; wiring lives in main.ts.
 */

import type { KiraConfig } from './config';
import type { Backend, CameraEvent, HaState, KiraStatus, OrbState, TranscriptLine } from './types';

const ROOM_DOMAINS = ['light', 'switch', 'fan', 'cover'];

const lastMarkup = new WeakMap<Element, string>();

function esc(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function paint(element: Element | null, html: string): void {
  if (!element) return;
  if (lastMarkup.get(element) === html) return;
  lastMarkup.set(element, html);
  element.innerHTML = html;
}

function byId<T extends HTMLElement = HTMLElement>(id: string): T {
  const element = document.getElementById(id);
  if (!element) throw new Error(`missing element #${id}`);
  return element as T;
}

function friendly(entity: HaState): string {
  return String(entity.attributes.friendly_name ?? entity.entity_id.split('.').slice(1).join(' '));
}

function relative(iso?: string): string {
  if (!iso) return '';
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return '';
  const minutes = Math.max(0, Math.round((Date.now() - then) / 60000));
  if (minutes < 1) return 'now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function remainingSeconds(entity: HaState): number {
  const attrs = entity.attributes;
  const finishesAt = typeof attrs.finishes_at === 'string' ? Date.parse(attrs.finishes_at) : NaN;
  if (!Number.isNaN(finishesAt)) return Math.max(0, Math.round((finishesAt - Date.now()) / 1000));
  if (typeof attrs.remaining === 'string') {
    return attrs.remaining.split(':').reverse().reduce((total, part, index) => total + Number(part) * 60 ** index, 0);
  }
  return 0;
}

function mmss(total: number): string {
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

function muteSlug(value: string): string {
  return value
    .toLowerCase()
    .replace(/\bkira\b/g, '')
    .replace(/\bsatellite\b/g, '')
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
}

export class Hud {
  private room = 'all';
  private linkConnected = true;
  private linkMock = true;
  private alertEvent: CameraEvent | null = null;
  private orbValue: OrbState = 'idle';
  private engineLabel = 'local';

  constructor(
    private readonly backend: Backend,
    private readonly config: KiraConfig,
    private readonly callService: (domain: string, service: string, data: Record<string, unknown>) => Promise<void>,
  ) {
    document.addEventListener('click', (event) => void this.onClick(event));
  }

  // ------------------------------------------------------------------- events
  private async onClick(raw: Event): Promise<void> {
    const target = (raw.target as HTMLElement | null)?.closest<HTMLElement>(
      '[data-toggle],[data-scene],[data-script],[data-tab],[data-transport],[data-volume],[data-clear-transcript],[data-mute]',
    );
    if (!target) return;

    try {
      if ('clearTranscript' in target.dataset) {
        const ok = await this.backend.clearTranscript();
        const status = document.getElementById('composer-status');
        if (status) status.textContent = ok ? 'Transcript cleared.' : 'Could not clear the transcript.';
        return;
      }
      if (target.dataset.tab) {
        this.room = target.dataset.tab;
        this.renderHome();
        return;
      }
      if (target.dataset.toggle) {
        const entity = target.dataset.toggle;
        const domain = entity.split('.')[0];
        await this.callService(domain, 'toggle', { entity_id: entity });
        return;
      }
      if (target.dataset.mute) {
        await this.callService('input_boolean', 'toggle', { entity_id: target.dataset.mute });
        return;
      }
      if (target.dataset.scene) {
        await this.callService('scene', 'turn_on', { entity_id: target.dataset.scene });
        return;
      }
      if (target.dataset.script) {
        await this.callService('script', 'turn_on', { entity_id: target.dataset.script });
        return;
      }
      if (target.dataset.transport) {
        const entity = target.dataset.entity ?? '';
        if (target.dataset.transport === 'volume_down' || target.dataset.transport === 'volume_up') {
          const state = this.backend.states[entity];
          const current = Number(state?.attributes.volume_level ?? 0.3);
          const next = Math.min(1, Math.max(0, current + (target.dataset.transport === 'volume_up' ? 0.1 : -0.1)));
          await this.callService('media_player', 'volume_set', { entity_id: entity, volume_level: Number(next.toFixed(2)) });
        } else {
          await this.callService('media_player', target.dataset.transport, { entity_id: entity });
        }
        return;
      }
      if (target.dataset.volume) {
        const entity = target.dataset.entity ?? '';
        const level = Number(target.dataset.volume);
        await this.callService('media_player', 'volume_set', { entity_id: entity, volume_level: level });
      }
    } catch (error) {
      console.warn('[kira] service call failed', error);
      const status = document.getElementById('composer-status');
      if (status) status.textContent = 'Home Assistant refused that command. Nothing changed.';
    }
  }

  // -------------------------------------------------------------------- state
  setLink(connected: boolean, mock: boolean): void {
    this.linkConnected = connected;
    this.linkMock = mock;
    const label = mock ? 'mock data' : connected ? 'link ok' : 'link down';
    byId('bridge-state').textContent = label;
  }

  setOrb(state: OrbState, latencyMs?: number, engine?: string): void {
    this.orbValue = state;
    byId('orb-state-value').textContent = state;
    if (typeof latencyMs === 'number') byId('orb-latency').textContent = `${latencyMs} ms`;
    if (engine) {
      this.engineLabel = engine;
      byId('orb-engine').textContent = engine;
    }
    const live = byId('orb-live');
    const phrases: Record<OrbState, string> = {
      idle: 'KIRA is idle',
      wake: 'Wake word heard',
      listening: 'KIRA is listening',
      thinking: 'KIRA is thinking',
      speaking: 'KIRA is speaking',
      alert: 'KIRA has an alert',
    };
    live.textContent = phrases[state];
  }

  // --------------------------------------------------------------- all panels
  renderAll(): void {
    this.renderStates();
    this.renderStatus();
    this.renderTranscript();
    this.tick();
  }

  renderStates(): void {
    this.renderHome();
    this.renderTimers();
    this.renderMedia();
    this.renderSatellites();
    this.renderStrip();
  }

  renderStatus(): void {
    this.renderSystem();
    this.renderSatellites();
    this.renderCameras();
  }

  // ------------------------------------------------------------------- house
  private roomGroups(): { id: string; name: string; entities: HaState[] }[] {
    const states = Object.values(this.backend.states);
    const inDomain = states.filter((s) => ROOM_DOMAINS.includes(s.entity_id.split('.')[0]));
    const groups: { id: string; name: string; entities: HaState[] }[] = [
      { id: 'all', name: 'All', entities: inDomain },
    ];
    for (const area of this.backend.areas) {
      const entities = inDomain.filter((s) => this.backend.entityAreas[s.entity_id] === area.area_id);
      if (entities.length) groups.push({ id: area.area_id, name: area.name, entities });
    }
    return groups.filter((group) => group.entities.length > 0 || group.id === 'all');
  }

  private renderHome(): void {
    const groups = this.roomGroups();
    if (!groups.some((group) => group.id === this.room)) this.room = 'all';

    paint(
      byId('rooms'),
      groups
        .map(
          (group) =>
            `<button class="tab" role="tab" type="button" data-tab="${esc(group.id)}" aria-selected="${
              group.id === this.room ? 'true' : 'false'
            }">${esc(group.name)}</button>`,
        )
        .join(''),
    );

    const active = groups.find((group) => group.id === this.room) ?? groups[0];
    const devices = [...(active?.entities ?? [])].sort((a, b) => friendly(a).localeCompare(friendly(b)));
    paint(
      byId('devices'),
      devices.length
        ? devices
            .map((entity) => {
              const on = entity.state === 'on' || entity.state === 'open';
              const dim =
                typeof entity.attributes.brightness === 'number'
                  ? ` · ${Math.round((Number(entity.attributes.brightness) / 255) * 100)}%`
                  : '';
              // The switch is a visual control; its state is in aria-pressed and
              // the accessible name carries both the device and the state. No
              // visible text, so nothing can be clipped at 46px wide.
              return `<div class="row">
                <span class="row__name">${esc(friendly(entity))}<span class="row__meta">${esc(dim)}</span></span>
                <button class="toggle" type="button" data-toggle="${esc(entity.entity_id)}"
                  aria-pressed="${on}"><span class="sr-only">${esc(friendly(entity))}, ${on ? 'on' : 'off'}</span></button>
              </div>`;
            })
            .join('')
        : '<p class="empty">No devices in this room yet.</p>',
    );

    const scenes = Object.values(this.backend.states).filter(
      (entity) => entity.entity_id.startsWith('scene.') || entity.entity_id.startsWith('script.kira_'),
    );
    paint(
      byId('scenes'),
      scenes
        .map((entity) => {
          const isScript = entity.entity_id.startsWith('script.');
          const attr = isScript ? `data-script="${esc(entity.entity_id)}"` : `data-scene="${esc(entity.entity_id)}"`;
          return `<button class="btn" type="button" ${attr}>${esc(friendly(entity))}</button>`;
        })
        .join('') || '<p class="empty">No scenes set up yet.</p>',
    );

    const onCount = devices.filter((entity) => entity.state === 'on').length;
    byId('home-hint').textContent = devices.length ? `${onCount}/${devices.length} on` : 'no devices';
  }

  // ------------------------------------------------------------------ timers
  private renderTimers(): void {
    const states = Object.values(this.backend.states);
    const timers = states.filter((entity) => entity.entity_id.startsWith('timer.'));
    const alarms = states.filter(
      (entity) => entity.entity_id.startsWith('input_datetime.') && entity.entity_id.includes('alarm'),
    );

    const timerRows = timers
      .map((entity) => {
        const active = entity.state === 'active';
        const seconds = active ? remainingSeconds(entity) : 0;
        return `<div class="row">
          <span class="row__name">${esc(friendly(entity))}</span>
          <span class="row__meta">${active ? mmss(seconds) : 'idle'}</span>
        </div>`;
      })
      .join('');

    const alarmRows = alarms
      .map(
        (entity) => `<div class="row">
          <span class="row__name">${esc(friendly(entity))}</span>
          <span class="row__meta">${esc(String(entity.state).slice(0, 5))}</span>
        </div>`,
      )
      .join('');

    const lists = states.filter((entity) => entity.entity_id.startsWith('todo.'));
    const listBlocks = lists
      .map((entity) => {
        const items = Array.isArray(entity.attributes.items)
          ? (entity.attributes.items as { summary?: string; status?: string }[])
          : [];
        const open = items.filter((item) => item.status !== 'completed');
        const rows = open
          .slice(0, 4)
          .map(
            (item) =>
              `<div class="row"><span class="row__name">${esc(item.summary ?? 'item')}</span><span class="row__meta">open</span></div>`,
          )
          .join('');
        const more = open.length > 4 ? `<p class="empty">+${open.length - 4} more</p>` : '';
        return `<p class="panel__hint">${esc(friendly(entity))}</p>${
          rows || '<p class="empty">List is empty.</p>'
        }${more}`;
      })
      .join('');

    paint(
      byId('timers'),
      `${timerRows}${alarmRows}${listBlocks}` ||
        '<p class="empty">No timers or lists yet. Say “KIRA, set a timer for ten minutes”.</p>',
    );
    byId('timers-hint').textContent = `${timers.filter((t) => t.state === 'active').length} active`;
  }

  // ------------------------------------------------------------------- media
  private activePlayer(): HaState | null {
    const players = Object.values(this.backend.states).filter((entity) =>
      entity.entity_id.startsWith('media_player.'),
    );
    return (
      players.find((entity) => ['playing', 'paused', 'buffering'].includes(entity.state)) ??
      players.find((entity) => entity.state !== 'unavailable' && entity.state !== 'off') ??
      players[0] ??
      null
    );
  }

  private renderMedia(): void {
    const player = this.activePlayer();
    if (!player) {
      paint(byId('media'), '<p class="empty">No media players yet.</p>');
      byId('transport').innerHTML = '';
    } else {
      const title = String(player.attributes.media_title ?? friendly(player));
      const sub = [player.attributes.app_name ?? player.attributes.media_artist, player.state]
        .filter(Boolean)
        .join(' · ');
      const volume = typeof player.attributes.volume_level === 'number'
        ? `${Math.round(Number(player.attributes.volume_level) * 100)}%`
        : '—';
      paint(
        byId('media'),
        `<div class="media">
          <div class="media__art" aria-hidden="true">♪</div>
          <div class="media__text">
            <div class="media__title">${esc(title)}</div>
            <div class="media__sub">${esc(sub)} · vol ${esc(volume)}</div>
          </div>
        </div>`,
      );
      const paused = player.state === 'paused';
      byId('transport').innerHTML = `
        <button class="btn" type="button" data-transport="media_previous_track" data-entity="${esc(player.entity_id)}">Prev</button>
        <button class="btn btn--primary" type="button" data-transport="${paused ? 'media_play' : 'media_pause'}" data-entity="${esc(player.entity_id)}">${paused ? 'Play' : 'Pause'}</button>
        <button class="btn" type="button" data-transport="media_next_track" data-entity="${esc(player.entity_id)}">Next</button>
        <button class="btn" type="button" data-transport="volume_down" data-entity="${esc(player.entity_id)}">Vol down</button>
        <button class="btn" type="button" data-transport="volume_up" data-entity="${esc(player.entity_id)}">Vol up</button>`;
    }

    const shortcuts = Object.values(this.backend.states).filter((entity) =>
      entity.entity_id.startsWith('script.kira_play_'),
    );
    paint(
      byId('jellyfin-shortcuts'),
      shortcuts
        .map(
          (entity) =>
            `<button class="btn" type="button" data-script="${esc(entity.entity_id)}">${esc(friendly(entity))}</button>`,
        )
        .join(''),
    );

    const link = byId<HTMLAnchorElement>('jellyfin-link');
    if (this.config.jellyfinUrl) {
      link.href = this.config.jellyfinUrl;
      link.target = '_blank';
      link.hidden = false;
    } else {
      link.hidden = true;
    }
  }

  // ------------------------------------------------------------------- strip
  private renderStrip(): void {
    const weather = Object.values(this.backend.states).find((entity) => entity.entity_id.startsWith('weather.'));
    if (!weather) {
      byId('weather').textContent = '—';
      return;
    }
    const temp = weather.attributes.temperature;
    const unit = String(weather.attributes.temperature_unit ?? '°C');
    // Home Assistant weather states are single words ("partlycloudy").
    const words: Record<string, string> = {
      partlycloudy: 'partly cloudy',
      'clear-night': 'clear night',
      'lightning-rainy': 'thunder and rain',
      'snowy-rainy': 'sleet',
      'windy-variant': 'windy',
    };
    const condition = words[weather.state] ?? weather.state.replace(/[-_]/g, ' ');
    byId('weather').textContent = `${condition} ${typeof temp === 'number' ? Math.round(temp) : '—'}${unit}`;
  }

  // -------------------------------------------------------------- satellites
  private muteEntity(satellite: { entity_id: string; name: string; area?: string | null }): string | null {
    const candidates = [
      satellite.area ?? '',
      satellite.name,
      satellite.entity_id.split('.').slice(1).join('.'),
    ];
    for (const candidate of candidates) {
      const slug = muteSlug(candidate);
      if (!slug) continue;
      const entity = `input_boolean.kira_dnd_${slug}`;
      if (this.backend.states[entity]) return entity;
    }
    return null;
  }

  private renderSatellites(): void {
    const fromStatus = this.backend.status?.satellites ?? [];
    const fromStates = Object.values(this.backend.states)
      .filter((entity) => entity.entity_id.startsWith('assist_satellite.'))
      .map((entity) => ({
        entity_id: entity.entity_id,
        name: friendly(entity),
        state: entity.state,
        area: this.backend.entityAreas[entity.entity_id] ?? null,
      }));
    const satellites = fromStatus.length ? fromStatus : fromStates;

    paint(
      byId('satellites'),
      satellites.length
        ? satellites
            .map((satellite) => {
              const offline = satellite.state === 'unavailable';
              const listening = satellite.state !== 'idle' && !offline;
              const mute = this.muteEntity(satellite);
              const muted = mute ? this.backend.states[mute]?.state === 'on' : false;
              const dot = offline ? 'bad' : muted ? 'warn' : listening ? 'warn' : 'good';
              const stateLabel = offline ? 'offline' : muted ? 'announcements off' : listening ? 'listening' : 'idle';
              return `<div class="row">
                <span class="row__name"><span class="dot dot--${dot}"></span> ${esc(satellite.name)}</span>
                <span class="row__meta">${esc(stateLabel)}</span>
                ${mute ? `<button class="btn btn--ghost mute-btn" type="button" data-mute="${esc(mute)}" aria-pressed="${muted}" title="${muted ? 'Resume' : 'Mute'} announcements from ${esc(satellite.name)}" aria-label="${muted ? 'Resume' : 'Mute'} announcements from ${esc(satellite.name)}">${muted ? 'Resume' : 'Mute'}</button>` : ''}
              </div>`;
            })
            .join('')
        : '<p class="empty">No satellites. Add them in Home Assistant.</p>',
    );
    const online = satellites.filter((satellite) => satellite.state !== 'unavailable').length;
    byId('satellites-hint').textContent = `${online}/${satellites.length} online`;
  }

  // ------------------------------------------------------------------ system
  private renderSystem(): void {
    const status: KiraStatus | null = this.backend.status;
    if (!status) {
      paint(byId('metrics'), '<p class="empty">Waiting for the bridge.</p>');
      paint(byId('services'), '');
      return;
    }

    const host = status.host;
    const gpu = status.gpu;
    const memUsed = host?.mem_total_mb && host.mem_available_mb ? host.mem_total_mb - host.mem_available_mb : null;
    const memPct = host?.mem_total_mb && memUsed ? Math.round((memUsed / host.mem_total_mb) * 100) : null;

    const metric = (label: string, value: string, pct: number | null = null, alert = false) => `
      <div class="metric">
        <span class="metric__label">${label}</span>
        <span class="meter${alert ? ' meter--alert' : ''}"><span class="meter__fill" style="width:${pct ?? 0}%"></span></span>
        <span class="metric__value">${esc(value)}</span>
      </div>`;

    const rows = [
      metric('cpu', host?.cpu_percent != null ? `${host.cpu_percent.toFixed(0)}%` : '—', host?.cpu_percent ?? 0),
      metric('ram', memPct != null ? `${memPct}%` : '—', memPct ?? 0, (memPct ?? 0) > 88),
      metric('gpu', gpu?.present ? `${gpu.busy_percent ?? 0}%` : 'n/a', gpu?.busy_percent ?? 0),
      metric(
        'vram',
        gpu?.vram_used_mb && gpu.vram_total_mb ? `${(gpu.vram_used_mb / 1024).toFixed(1)}/${(gpu.vram_total_mb / 1024).toFixed(0)}G` : '—',
        gpu?.vram_used_mb && gpu.vram_total_mb ? Math.round((gpu.vram_used_mb / gpu.vram_total_mb) * 100) : 0,
      ),
      metric('temp', host?.cpu_temp_c != null ? `${host.cpu_temp_c.toFixed(0)}°C` : '—', Math.min(100, host?.cpu_temp_c ?? 0), (host?.cpu_temp_c ?? 0) > 84),
    ].join('');

    const brain = status.ollama;
    paint(
      byId('metrics'),
      `${rows}
       <p class="panel__hint">${esc(brain?.brain_loaded ? `${brain.brain_model} loaded` : `${brain?.brain_model ?? 'model'} not loaded`)} · brain ${esc(status.brain?.mode ?? 'local')}</p>`,
    );

    const services = status.services ?? {};
    const labels: Record<string, string> = {
      homeassistant: 'HA',
      hermes: 'Hermes',
      ollama: 'Ollama',
      whisper: 'Whisper',
      piper: 'Piper',
      openwakeword: 'Wake',
      zigbee: 'Zigbee',
      frigate: 'Frigate',
    };
    paint(
      byId('services'),
      Object.entries(labels)
        .map(([key, label]) => {
          const value = services[key];
          const dot = value === true ? 'good' : value === false ? 'bad' : 'idle';
          const text = value === true ? 'online' : value === false ? 'down' : 'unknown';
          return `<div class="row"><span class="row__name"><span class="dot dot--${dot}"></span> ${label}</span>
            <span class="row__meta">${text}</span></div>`;
        })
        .join(''),
    );
    byId('system-hint').textContent = status.hermes?.up ? 'hermes up' : 'hermes down';
  }

  // ----------------------------------------------------------------- cameras
  private cameras(): string[] {
    const configured = this.backend.status?.cameras;
    if (configured && configured.length) return configured;
    const seen = new Set(this.backend.cameraEvents.map((event) => event.camera).filter(Boolean));
    return [...seen];
  }

  renderCameras(): void {
    const cameras = this.cameras();
    const host = byId('cameras');
    byId('cameras-empty').hidden = cameras.length > 0;
    const recentAlert = this.backend.cameraEvents.find(
      (event) => Date.now() - Date.parse(event.created_at) < 120_000,
    );

    paint(
      host,
      cameras
        .map((camera) => {
          const latest = this.backend.cameraEvents.find((event) => event.camera === camera);
          const alert = recentAlert?.camera === camera;
          return `<figure class="camera camera--nosignal${alert ? ' camera--alert' : ''}" data-camera="${esc(camera)}">
            <img alt="${esc(camera.replace(/_/g, ' '))} camera" data-camera-img="${esc(camera)}" />
            <figcaption class="camera__tag">
              <span>${esc(camera.replace(/_/g, ' '))}</span>
              <span>${esc(latest ? relative(latest.created_at) : 'live')}</span>
            </figcaption>
          </figure>`;
        })
        .join(''),
    );

    for (const camera of cameras) void this.loadFrame(camera);
    byId('cameras-hint').textContent = cameras.length ? `${cameras.length} feeds` : 'none';
  }

  private async loadFrame(camera: string): Promise<void> {
    const url = await this.backend.cameraFrame(camera);
    const img = document.querySelector<HTMLImageElement>(`img[data-camera-img="${CSS.escape(camera)}"]`);
    if (!img) return;
    const figure = img.closest('.camera');
    if (url) {
      img.src = url;
      img.hidden = false;
      figure?.classList.remove('camera--nosignal');
    } else {
      img.hidden = true;
      img.removeAttribute('src');
      figure?.classList.add('camera--nosignal');
    }
  }

  // --------------------------------------------------------------- transcript
  renderTranscript(): void {
    const lines: TranscriptLine[] = this.backend.transcript.slice(-30);
    paint(
      byId('transcript'),
      lines.length
        ? lines
            .map(
              (line) => `<div class="line line--${line.role === 'system' ? 'user' : line.role}">
                <span class="line__who">${esc(line.role === 'kira' ? 'KIRA' : line.role === 'system' ? 'SYS' : 'YOU')}</span>
                <span class="line__text">${esc(line.text)}</span>
              </div>`,
            )
            .join('')
        : '<p class="empty">Nothing said yet. Say “KIRA”, or type below.</p>',
    );
    const body = byId('transcript');
    body.scrollTop = body.scrollHeight;
  }

  // -------------------------------------------------------------------- tick
  tick(): void {
    const now = new Date();
    const clock = byId<HTMLTimeElement>('clock');
    clock.textContent = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    clock.dateTime = now.toISOString();

    // Only the live countdowns are rewritten per second.
    const timers = Object.values(this.backend.states).filter(
      (entity) => entity.entity_id.startsWith('timer.') && entity.state === 'active',
    );
    if (!timers.length) return;
    document.querySelectorAll<HTMLElement>('#timers .row').forEach((row, index) => {
      const entity = timers[index];
      const meta = row.querySelector('.row__meta');
      if (entity && meta) meta.textContent = mmss(remainingSeconds(entity));
    });
  }

  // -------------------------------------------------------------------- alert
  showAlert(event: CameraEvent, spoken?: string): void {
    this.alertEvent = event;
    const overlay = byId('alert');
    byId('alert-title').textContent = `${event.camera.replace(/_/g, ' ')} — person`;
    byId('alert-text').textContent =
      event.description || spoken || 'A person was detected, but no description came back from the vision model.';
    const image = byId<HTMLImageElement>('alert-image');
    image.hidden = true;
    image.removeAttribute('src');
    overlay.hidden = false;
    byId('alert-dismiss').focus();

    void this.backend.eventFrame(event.id).then((url) => {
      if (!url || this.alertEvent?.id !== event.id) return;
      image.src = url;
      image.hidden = false;
    });
  }

  hideAlert(): void {
    this.alertEvent = null;
    byId('alert').hidden = true;
  }

  get alertOpen(): boolean {
    return !byId('alert').hidden;
  }

  get orbState(): OrbState {
    return this.orbValue;
  }

  get engine(): string {
    return this.engineLabel;
  }

  get mockMode(): boolean {
    return this.linkMock;
  }

  get linkState(): boolean {
    return this.linkConnected;
  }

  toggleSoundLabel(muted: boolean): void {
    const button = byId<HTMLButtonElement>('sound-toggle');
    button.textContent = muted ? 'Sound off' : 'Sound on';
    button.setAttribute('aria-pressed', String(!muted));
  }
}
