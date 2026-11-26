/**
 * The optional layers' panel furniture.
 *
 * Kept out of ui.ts on purpose: the house panel must render with no bridge at
 * all, so everything here is additive and fails quietly. A missing endpoint
 * leaves an empty panel, not a broken dashboard.
 */

import type { KiraConfig } from './config';
import type { Backend, BackendEvent } from './types';

interface NetSnapshot {
  up?: boolean;
  measured_up?: boolean;
  manual_offline?: boolean;
  reason?: string;
  latency_ms?: number | null;
  checked_at?: string;
}

interface WantedItem {
  id: string;
  title: string;
  artist: string;
  album?: string | null;
  status: 'wanted' | 'bought' | 'added';
  played_from?: string | null;
}

interface SocialAction {
  id: string;
  service: string;
  kind: string;
  state: string;
  target?: string | null;
  payload_preview?: string | null;
  asked_at?: string;
  reason?: string | null;
}

const STATUS_LABEL: Record<string, string> = { wanted: 'WANTED', bought: 'BOUGHT', added: 'INSTALLED' };

function esc(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function ago(iso?: string): string {
  if (!iso) return '';
  const minutes = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  if (Number.isNaN(minutes)) return '';
  if (minutes < 1) return 'now';
  if (minutes < 60) return `${minutes}m ago`;
  return `${Math.round(minutes / 60)}h ago`;
}

export class Layers {
  private net: NetSnapshot = {};
  private library: WantedItem[] = [];
  private social: { actions: SocialAction[]; pending: SocialAction | null; social_off?: boolean; services?: { service: string; enabled: boolean | number; read_only: boolean | number }[] } = {
    actions: [],
    pending: null,
  };
  private chip: HTMLElement | null = null;
  private sourceBadge: HTMLElement | null = null;
  private lastProv: string | null = null;
  /** False when the bridge did not answer, so empty panels say why. */
  private reachable = true;

  constructor(
    private readonly backend: Backend,
    private readonly config: KiraConfig,
  ) {}

  init(): void {
    this.mountChip();
    this.mountSourceBadge();
    this.mountPanel('library');
    this.mountPanel('social');
    this.mountToasts();
    this.backend.on((event) => void this.onEvent(event));
    document.addEventListener('click', (event) => void this.onClick(event));
    void this.refreshAll();
    window.setInterval(() => void this.refreshNet(), 30_000);
  }

  // ------------------------------------------------------------------ mounting
  private mountChip(): void {
    const meta = document.querySelector('.strip__meta');
    if (!meta) return;
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.id = 'net-chip';
    chip.className = 'net-switch';
    chip.dataset.layer = 'net-offline';
    chip.title = 'Internet gate';
    chip.setAttribute('role', 'switch');
    chip.setAttribute('aria-checked', 'true');
    chip.setAttribute('aria-label', 'Internet');
    chip.innerHTML =
      '<span class="net-switch__track" aria-hidden="true"><span class="net-switch__thumb"></span></span>' +
      '<span class="net-switch__copy">' +
      '<span class="net-switch__label">Internet</span>' +
      '<span class="net-switch__state" id="net-state">checking</span>' +
      '</span>';
    meta.insertBefore(chip, meta.firstChild);
    this.chip = chip;
  }

  private mountSourceBadge(): void {
    const head = document.querySelector('.area-media .panel__head');
    if (!head) return;
    const badge = document.createElement('span');
    badge.id = 'media-source';
    badge.className = 'chip media-source';
    badge.hidden = true;
    head.insertBefore(badge, head.querySelector('#jellyfin-link'));
    this.sourceBadge = badge;
  }

  private mountPanel(kind: 'library' | 'social'): void {
    const main = document.getElementById('main');
    if (!main || document.getElementById(`panel-${kind}`)) return;
    const section = document.createElement('section');
    section.className = `panel layer-panel area-${kind}`;
    section.id = `panel-${kind}`;
    section.setAttribute('aria-labelledby', `${kind}-title`);
    section.innerHTML =
      kind === 'library'
        ? `<div class="panel__head">
             <h2 class="panel__title" id="library-title">Library</h2>
             <button class="btn btn--ghost" type="button" data-layer="scan">Scan drop folder</button>
           </div>
           <div class="panel__body">
             <div class="layer-list" id="library-list"><p class="empty">Nothing wanted yet.</p></div>
             <p class="panel__hint" id="library-hint">wanted · bought · installed</p>
           </div>`
        : `<div class="panel__head">
             <h2 class="panel__title" id="social-title">Social</h2>
             <span class="chip" id="social-state">off</span>
           </div>
           <div class="panel__body">
             <div id="social-pending"></div>
             <div class="layer-list" id="social-log"></div>
             <div class="transport" id="social-controls"></div>
           </div>`;
    main.appendChild(section);
  }

  private mountToasts(): void {
    if (document.getElementById('toast-host')) return;
    const host = document.createElement('div');
    host.id = 'toast-host';
    host.className = 'toast-host';
    host.setAttribute('role', 'status');
    host.setAttribute('aria-live', 'polite');
    document.body.appendChild(host);
  }

  private toast(text: string): void {
    const host = document.getElementById('toast-host');
    if (!host) return;
    const node = document.createElement('div');
    node.className = 'toast';
    node.textContent = text;
    host.appendChild(node);
    window.setTimeout(() => node.remove(), 5200);
  }

  // ------------------------------------------------------------------- events
  private async onEvent(event: BackendEvent): Promise<void> {
    if (event.type === 'transcript') {
      this.paintLastProv();
      return;
    }
    if (event.type !== 'layer') return;
    const payload = event.payload;
    const kind = String(payload.type ?? '');
    switch (kind) {
      case 'net':
        this.net = payload as unknown as NetSnapshot;
        this.renderNet();
        break;
      case 'web':
        this.renderProvenance(payload);
        break;
      case 'music':
        this.renderMusic(payload);
        break;
      case 'library':
        if (payload.action === 'imported') {
          this.toast(payload.spoken ? String(payload.spoken) : `Added ${String(payload.title ?? 'track')} to your library.`);
        } else if (payload.action === 'rejected') {
          this.toast(`Import rejected: ${String(payload.reason ?? 'unknown')}`);
        }
        void this.refreshLibrary();
        break;
      case 'social':
        void this.refreshSocial();
        break;
      default:
        break;
    }
  }

  // --------------------------------------------------------------------- net
  private async refreshAll(): Promise<void> {
    await Promise.all([this.refreshNet(), this.refreshLibrary(), this.refreshSocial()]);
  }

  private async refreshNet(): Promise<void> {
    const net = await this.api<NetSnapshot>('/api/net');
    if (net) {
      this.net = net;
      this.reachable = true;
    } else {
      this.net = {};
      this.reachable = false;
    }
    this.renderNet();
  }

  private renderNet(): void {
    if (!this.chip) return;
    if (!this.reachable) {
      // Unknown is not offline. Say so instead of guessing.
      const state = document.getElementById('net-state');
      if (state) state.textContent = 'unknown';
      this.chip.dataset.net = 'unknown';
      this.chip.setAttribute('aria-checked', 'false');
      this.chip.setAttribute('aria-label', 'Internet: unknown. The bridge is not reachable.');
      this.chip.title = 'Internet: the bridge is not reachable';
      return;
    }
    const offline = this.net.manual_offline === true;
    const up = this.net.up === true;
    const state = document.getElementById('net-state');
    if (state) {
      state.textContent = offline
        ? 'off · local'
        : up
          ? (this.net.latency_ms ? `on · ${this.net.latency_ms} ms` : 'on')
          : 'on · no link';
    }
    this.chip.dataset.net = up && !offline ? 'online' : 'offline';
    // The switch is policy: checked means the internet is allowed, not that the
    // line is currently answering. The measured state is the small text.
    this.chip.setAttribute('aria-checked', String(!offline));
    this.chip.setAttribute(
      'aria-label',
      offline
        ? 'Internet allowed: off. Local control only. Turn it on.'
        : 'Internet allowed: on. Turn it off.',
    );
    const detail = offline ? 'internet turned off by hand' : String(this.net.reason ?? 'unchecked');
    const latency = this.net.latency_ms ? ` · ${this.net.latency_ms} ms` : '';
    const action = offline ? 'click to allow it again' : 'click to switch it off';
    this.chip.title = `Internet gate: ${detail}${latency} · ${ago(this.net.checked_at) || 'not checked'} · ${action}`;
  }

  // -------------------------------------------------------------- provenance
  private renderProvenance(payload: Record<string, unknown>): void {
    const box = document.getElementById('transcript');
    if (!box) return;
    const used = payload.used_web === true;
    const sources = Array.isArray(payload.sources) ? (payload.sources as { title?: string; url?: string }[]) : [];
    const line = document.createElement('div');
    line.className = 'transcript__prov transcript__prov--last';
    box.querySelectorAll('.transcript__prov--last').forEach((old) => old.classList.remove('transcript__prov--last'));
    if (used && sources.length) {
      line.textContent = `SOURCES · ${sources.map((s) => s.title || s.url || 'source').slice(0, 3).join(' · ')}`;
    } else {
      line.textContent = `LOCAL KNOWLEDGE${payload.degraded_reason ? ` · web ${String(payload.degraded_reason)}` : ' · no web source'}`;
    }
    this.lastProv = line.textContent;
    box.appendChild(line);
    box.scrollTop = box.scrollHeight;
  }

  /** The transcript is re-rendered wholesale; keep the last provenance under it. */
  private paintLastProv(): void {
    if (!this.lastProv) return;
    const box = document.getElementById('transcript');
    if (!box || box.querySelector('.transcript__prov')) return;
    const line = document.createElement('div');
    line.className = 'transcript__prov transcript__prov--last';
    line.textContent = this.lastProv;
    box.appendChild(line);
  }

  private renderMusic(payload: Record<string, unknown>): void {
    if (!this.sourceBadge) return;
    const source = String(payload.source ?? '');
    if (!source) return;
    this.sourceBadge.hidden = false;
    this.sourceBadge.textContent = String(payload.badge ?? source.toUpperCase());
    this.sourceBadge.className = `chip media-source ${source === 'local' ? 'chip--good' : ''}`;
    if (payload.note) this.toast(String(payload.note));
    if (payload.fallback_from) this.toast(`${String(payload.fallback_from).toUpperCase()} unavailable — playing ${source.toUpperCase()}.`);
  }

  // ----------------------------------------------------------------- library
  private async refreshLibrary(): Promise<void> {
    const body = await this.api<{ items: WantedItem[] }>('/api/library/items');
    if (!body) {
      this.renderLibrary('unreachable');
      return;
    }
    this.library = body.items ?? [];
    this.renderLibrary();
  }

  private renderLibrary(mode?: 'unreachable'): void {
    const list = document.getElementById('library-list');
    const scan = document.querySelector<HTMLButtonElement>('[data-layer="scan"]');
    if (!list) return;
    if (mode === 'unreachable') {
      list.innerHTML = '<p class="empty">Bridge not reachable — no wanted list to show.</p>';
      if (scan) scan.disabled = true;
      return;
    }
    if (scan) scan.disabled = false;
    if (!this.library.length) {
      list.innerHTML = '<p class="empty">Nothing wanted yet. Stream something and say “add it”.</p>';
      return;
    }
    list.innerHTML = this.library
      .slice(0, 12)
      .map(
        (item) => `<div class="layer-row">
          <span class="chip chip--${item.status === 'added' ? 'good' : item.status === 'bought' ? '' : 'warn'}">${STATUS_LABEL[item.status] ?? item.status}</span>
          <div class="layer-row__meta">
            <strong>${esc(item.title)}</strong>
            <span>${esc(item.artist)}${item.album ? ` · ${esc(item.album)}` : ''}</span>
          </div>
          <button class="btn btn--ghost" type="button" data-layer="play" data-id="${esc(item.id)}">Play</button>
          <button class="btn btn--ghost" type="button" data-layer="bought" data-id="${esc(item.id)}" ${item.status === 'wanted' ? '' : 'hidden'}>Bought</button>
        </div>`,
      )
      .join('');
  }

  // ------------------------------------------------------------------ social
  private async refreshSocial(): Promise<void> {
    const body = await this.api<typeof this.social>('/api/social/actions');
    if (!body) {
      this.social = { actions: [], pending: null, social_off: true };
      this.renderSocial('unreachable');
      return;
    }
    this.social = body;
    this.renderSocial();
  }

  private renderSocial(mode?: 'unreachable'): void {
    const state = document.getElementById('social-state');
    const pending = document.getElementById('social-pending');
    const log = document.getElementById('social-log');
    const controls = document.getElementById('social-controls');
    if (!state || !pending || !log || !controls) return;

    if (mode === 'unreachable') {
      state.textContent = 'unknown';
      state.className = 'chip chip--warn';
      pending.innerHTML = '';
      log.innerHTML = '<p class="empty">Bridge not reachable — social state unknown.</p>';
      // Keep the controls visible but inert: the panel should never look like
      // it lost its kill switch.
      controls.innerHTML = `<button class="btn" type="button" disabled>Social is off</button>
        <button class="btn btn--ghost" type="button" disabled>YouTube (read only)</button>`;
      return;
    }

    const off = this.social.social_off !== false;
    // "Read only" is a claim about every enabled service, not just the default.
    const writes = (this.social.services ?? []).some(
      (service) => Boolean(service.enabled) && !Boolean(service.read_only),
    );
    state.textContent = off ? 'off' : writes ? 'on · writes need a yes' : 'on · read only';
    state.className = `chip ${off ? '' : 'chip--warn'}`;

    pending.innerHTML = this.social.pending
      ? `<div class="layer-confirm">
           <p>${esc(this.social.pending.payload_preview ?? '')}</p>
           <p class="panel__hint">${esc(this.social.pending.service)} · ${esc(this.social.pending.kind)} · asked ${ago(this.social.pending.asked_at)}</p>
           <div class="transport">
             <button class="btn btn--primary" type="button" data-layer="confirm" data-id="${esc(this.social.pending.id)}">Confirm</button>
             <button class="btn" type="button" data-layer="decline" data-id="${esc(this.social.pending.id)}">No</button>
           </div>
         </div>`
      : '';

    const actions = this.social.actions ?? [];
    log.innerHTML = actions.length
      ? actions
          .slice(0, 8)
          .map(
            (action) => `<div class="layer-row layer-row--log">
              <span class="chip">${esc(action.service)}</span>
              <div class="layer-row__meta"><strong>${esc(action.kind)}</strong><span>${esc(action.target ?? action.payload_preview ?? '')}</span></div>
              <span class="panel__hint">${esc(action.state)}${action.reason ? ` · ${esc(action.reason)}` : ''}</span>
            </div>`,
          )
          .join('')
      : '<p class="empty">No social action has run on this box.</p>';

    const youtube = (this.social.services ?? []).find((service) => service.service === 'youtube');
    controls.innerHTML = `<button class="btn" type="button" data-layer="social-off" aria-pressed="${off}">${off ? 'Social is off' : 'Turn social off'}</button>
      <button class="btn btn--ghost" type="button" data-layer="youtube">${youtube?.enabled ? 'YouTube enabled' : 'Enable YouTube (read only)'}</button>`;
    // The kill switch is always the first control, even with no services wired.
  }

  // ------------------------------------------------------------------ actions
  private async onClick(raw: Event): Promise<void> {
    const target = (raw.target as HTMLElement | null)?.closest<HTMLElement>('[data-layer]');
    if (!target) return;
    const action = target.dataset.layer;
    const id = target.dataset.id ?? '';

    if (action === 'net-offline') {
      if (!this.reachable) {
        this.toast('Bridge not reachable.');
        return;
      }
      const button = target as HTMLButtonElement;
      const offline = this.net.manual_offline === true;
      button.disabled = true;
      const result = await this.api<NetSnapshot>('/api/net/offline', {
        method: 'PUT',
        body: JSON.stringify({ manual_offline: !offline }),
      });
      button.disabled = false;
      if (!result) {
        this.toast('The bridge did not answer. Nothing changed.');
        return;
      }
      this.net = result;
      this.reachable = true;
      this.renderNet();
      this.toast(result.manual_offline ? 'Internet off. Local control only.' : 'Internet gate restored.');
      return;
    }

    if (action === 'scan') {
      if (!this.reachable) {
        this.toast('Bridge not reachable.');
        return;
      }
      target.setAttribute('disabled', 'true');
      const result = await this.api<{ results: { state: string; reason?: string }[] }>('/api/library/import', { method: 'POST' });
      target.removeAttribute('disabled');
      if (result) {
        const imported = result.results.filter((row) => row.state === 'imported').length;
        const rejected = result.results.filter((row) => row.state === 'rejected').length;
        this.toast(imported || rejected ? `Imported ${imported}, rejected ${rejected}.` : 'Drop folder is empty.');
        void this.refreshLibrary();
      }
      return;
    }
    if (action === 'play') {
      const item = this.library.find((row) => row.id === id);
      if (!item) return;
      const result = await this.api<Record<string, unknown>>('/api/music/play', {
        method: 'POST',
        body: JSON.stringify({ query: `${item.title} ${item.artist}` }),
      });
      if (result) this.renderMusic(result);
      return;
    }
    if (action === 'bought') {
      await this.api(`/api/library/items/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: 'bought' }),
      });
      void this.refreshLibrary();
      return;
    }
    if (action === 'confirm' || action === 'decline') {
      const body = JSON.stringify({ decision: action === 'confirm' ? 'yes' : 'no', decided_by: 'ui' });
      const result = await this.api<{ state: string; result?: string; reason?: string }>(
        `/api/social/${encodeURIComponent(id)}/confirm`,
        { method: 'POST', body },
      );
      if (result) this.toast(result.state === 'done' ? String(result.result ?? 'Done.') : `Not done: ${String(result.reason ?? result.state)}`);
      void this.refreshSocial();
      return;
    }
    if (action === 'social-off') {
      const off = this.social.social_off !== false;
      await this.api('/api/social/off', { method: 'PUT', body: JSON.stringify({ off: !off }) });
      void this.refreshSocial();
      return;
    }
    if (action === 'youtube') {
      const youtube = (this.social.services ?? []).find((service) => service.service === 'youtube');
      await this.api('/api/social/youtube/enabled', {
        method: 'PUT',
        body: JSON.stringify({ enabled: !youtube?.enabled, read_only: true }),
      });
      void this.refreshSocial();
    }
  }

  // --------------------------------------------------------------------- http
  private async api<T>(path: string, init: RequestInit = {}): Promise<T | null> {
    try {
      const response = await fetch(`${this.config.bridgeUrl}${path}`, {
        ...init,
        headers: {
          Authorization: `Bearer ${this.config.bridgeToken}`,
          'Content-Type': 'application/json',
          ...(init.headers ?? {}),
        },
        signal: AbortSignal.timeout(10_000),
      });
      if (!response.ok) return null;
      return (await response.json()) as T;
    } catch {
      return null;
    }
  }
}
