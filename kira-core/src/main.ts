/**
 * KIRA CORE entry point.
 *
 * Boot order matters: pick a backend (live if configured, mock otherwise),
 * paint once, then run the boot animation over the top. A wall panel that shows
 * a boot screen over an empty grid for six seconds is worse than one that is
 * already showing real state when the animation lifts.
 */

import './styles/app.css';

import { loadConfig, lowPowerRequested, type KiraConfig } from './config';
import { Layers } from './layers';
import { LiveBackend } from './live';
import { MockBackend } from './mock';
import { Orb } from './orb';
import { SoundKit } from './sound';
import { Hud } from './ui';
import type { Backend, CameraEvent, OrbState } from './types';

const BOOT_LINES = [
  'mount /dev/kira .......... ok',
  'wyoming bus .............. 4 services',
  'home assistant ........... linked',
  'hermes agent ............. hermes3:8b-64k',
  'frigate .................. 2 cameras',
  'voice pipeline ........... ready',
  'privacy .................. local only',
];

const delay = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

let config: KiraConfig | null = null;

const SCREEN_MAX_WIDTH = 1600;

/**
 * One frame of whatever the user picks, as a JPEG data URL.
 *
 * The browser asks which surface to share; KIRA never captures on its own and
 * never records a stream, it takes one frame and stops every track.
 */
async function grabScreenFrame(): Promise<string | null> {
  const media = navigator.mediaDevices;
  if (!media?.getDisplayMedia) return null;

  const stream = await media.getDisplayMedia({ video: { frameRate: 1 }, audio: false });
  try {
    const video = document.createElement('video');
    video.srcObject = stream;
    video.muted = true;
    await video.play();

    type FrameCallback = (callback: () => void) => number;
    const nextFrame = (video as HTMLVideoElement & { requestVideoFrameCallback?: FrameCallback })
      .requestVideoFrameCallback;
    await new Promise<void>((resolve) => {
      if (nextFrame) nextFrame.call(video, () => resolve());
      else window.setTimeout(resolve, 400);
    });

    const sourceWidth = video.videoWidth || SCREEN_MAX_WIDTH;
    const sourceHeight = video.videoHeight || Math.round(SCREEN_MAX_WIDTH * 0.5625);
    const width = Math.min(SCREEN_MAX_WIDTH, sourceWidth);
    const height = Math.max(1, Math.round(sourceHeight * (width / sourceWidth)));

    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext('2d');
    if (!context) return null;
    context.drawImage(video, 0, 0, width, height);
    return canvas.toDataURL('image/jpeg', 0.82);
  } finally {
    stream.getTracks().forEach((track) => track.stop());
  }
}

async function animatedBoot(sound: SoundKit): Promise<void> {
  const overlay = document.getElementById('boot');
  const log = document.getElementById('boot-log');
  const bar = document.getElementById('boot-bar');
  const status = document.getElementById('boot-status');
  const skip = document.getElementById('boot-skip');
  if (!overlay || !log || !bar || !status || !skip) return;

  let skipped = false;
  skip.addEventListener('click', () => {
    skipped = true;
  }, { once: true });

  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  for (let index = 0; index < BOOT_LINES.length; index += 1) {
    if (skipped) break;
    await delay(reduced ? 20 : index === 0 ? 140 : 230);
    log.insertAdjacentHTML('beforeend', `<span>${BOOT_LINES[index]}</span>`);
    bar.style.width = `${Math.round(((index + 1) / BOOT_LINES.length) * 100)}%`;
    if (index === 2) sound.play('boot');
  }

  status.textContent = 'KIRA CORE ONLINE';
  if (!skipped) {
    log.insertAdjacentHTML('beforeend', '<span>KIRA CORE ONLINE</span>');
    await delay(reduced ? 20 : 620);
  }
  overlay.classList.add('boot--done');
  window.setTimeout(() => {
    overlay.hidden = true;
  }, reduced ? 20 : 700);
}

async function chooseBackend(cfg: KiraConfig): Promise<{ backend: Backend; degraded: boolean }> {
  if (cfg.mock) return { backend: new MockBackend(), degraded: false };
  const live = new LiveBackend(cfg);
  try {
    await live.connect();
    return { backend: live, degraded: false };
  } catch (error) {
    console.error('[kira] live connection failed, falling back to mock data', error);
    return { backend: new MockBackend(), degraded: true };
  }
}

/**
 * Writes the room this panel speaks in to the top strip, so a mistyped
 * ?room= shows up before Look at screen tries to speak there.
 */
function showPanelRoom(room: string): void {
  const chip = document.getElementById('panel-room');
  if (!chip) return;
  chip.textContent = room ? `room ${room}` : 'room —';
  chip.title = room
    ? `Look at screen speaks in ${room}. Change it with ?room=<name>.`
    : 'No room set. Look at screen uses the default satellite.';
}

async function start(): Promise<void> {
  config = await loadConfig();
  showPanelRoom(config.room);
  const lowPower = lowPowerRequested(config);

  document.documentElement.dataset.power = lowPower ? 'low' : 'high';

  const sound = new SoundKit();
  const orbHost = document.getElementById('orb-canvas');
  const orbFallback = document.getElementById('orb-fallback');
  const orb = orbHost && orbFallback ? new Orb(orbHost, orbFallback) : null;
  orb?.setLowPower(lowPower);

  const { backend, degraded } = await chooseBackend(config);
  const hud = new Hud(backend, config, (domain, service, data) =>
    backend.callService(domain, service, data),
  );
  if (degraded) {
    backend.transcript.push({
      role: 'system',
      text: 'Home Assistant is not reachable from this panel. Showing mock data until it is.',
    });
  }
  hud.renderAll();
  hud.toggleSoundLabel(sound.isMuted);
  hud.setLink(false, backend.mock);

  // Optional layers add their own panels and chips. They fail quietly: with no
  // bridge, the house panel is exactly what it was before.
  new Layers(backend, config).init();

  // --------------------------------------------------------------- orb states
  let orbTimer: number | null = null;
  let lastAlert: (CameraEvent & { spoken?: string }) | null = null;

  const setOrb = (state: OrbState, holdMs?: number): void => {
    if (orbTimer !== null) window.clearTimeout(orbTimer);
    orbTimer = null;
    orb?.setState(state);
    hud.setOrb(state);
    if (holdMs) {
      orbTimer = window.setTimeout(() => {
        orb?.setState('idle');
        hud.setOrb('idle');
      }, holdMs);
    }
  };

  /** Shows the intruder alert. Also reachable from a test via window event. */
  const showCameraAlert = (alert: CameraEvent, spoken?: string): void => {
    lastAlert = { ...alert, spoken };
    sound.play('alert');
    setOrb('alert');
    hud.showAlert(alert, spoken);
    hud.renderCameras();
    orb?.setState('alert');
  };

  backend.on((event) => {
    switch (event.type) {
      case 'states':
        hud.renderStates();
        break;
      case 'status':
        hud.renderStatus();
        break;
      case 'transcript':
        hud.renderTranscript();
        break;
      case 'link':
        hud.setLink(event.connected, event.mock);
        break;
      case 'orb':
        if (Number.isFinite(event.level ?? NaN)) orb?.setLevel(Number(event.level));
        setOrb(event.state, event.state === 'speaking' ? 4200 : event.state === 'thinking' ? 25_000 : undefined);
        if (event.state === 'wake') {
          sound.play('wake');
          window.setTimeout(() => setOrb('listening'), 1400);
        }
        break;
      case 'alert':
        showCameraAlert(event.event, event.spoken);
        break;
      default:
        break;
    }
  });

  if (backend.mock) await backend.connect();

  // ------------------------------------------------------------------ polling
  window.setInterval(() => hud.tick(), 1000);
  window.setInterval(() => hud.renderCameras(), 10_000);

  // ---------------------------------------------------------------- composer
  const form = document.getElementById('composer') as HTMLFormElement | null;
  const input = document.getElementById('command') as HTMLInputElement | null;
  const send = document.getElementById('send') as HTMLButtonElement | null;
  const status = document.getElementById('composer-status');

  form?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const text = input?.value.trim() ?? '';
    if (!text) return;
    if (input) input.value = '';
    if (send) send.disabled = true;
    if (status) status.textContent = 'KIRA has it.';
    setOrb('thinking');
    try {
      const result = await backend.command(text);
      if (result) {
        hud.setOrb('speaking', result.latency_ms, result.engine);
        if (status) status.textContent = `KIRA answered in ${result.latency_ms ?? 0} ms via ${result.engine}.`;
        window.setTimeout(() => setOrb('idle'), 4200);
      } else if (status) {
        status.textContent = 'No answer. The bridge log has the reason.';
      }
    } finally {
      if (send) send.disabled = false;
      input?.focus();
    }
  });

  // -------------------------------------------------------------- screen look
  // One frame, on request, through the local vision model. The picture is not
  // stored anywhere; the description is spoken in this panel's room.
  const screenButton = document.getElementById('screen-look') as HTMLButtonElement | null;

  screenButton?.addEventListener('click', async () => {
    if (screenButton.disabled) return;
    screenButton.disabled = true;
    if (status) status.textContent = 'Choose what to share. One frame goes to your AI box.';
    try {
      const image = await grabScreenFrame();
      if (!image) {
        if (status) status.textContent = 'This browser cannot share a screen.';
        return;
      }
      setOrb('thinking');
      const result = await backend.screenLook(image);
      if (result) {
        hud.setOrb('speaking', undefined, 'vision');
        if (status) {
          status.textContent = result.spoken_to
            ? 'KIRA read the screen and said it in the room.'
            : 'KIRA read the screen, but no satellite answered.';
        }
        window.setTimeout(() => setOrb('idle'), 4200);
      } else {
        if (status) status.textContent = 'No answer. The bridge log has the reason.';
        setOrb('idle');
      }
    } catch (error) {
      const name = (error as DOMException | null)?.name;
      if (status) {
        status.textContent =
          name === 'NotAllowedError'
            ? 'Screen sharing was cancelled.'
            : 'The screen could not be captured.';
      }
      setOrb('idle');
    } finally {
      screenButton.disabled = false;
    }
  });

  // ----------------------------------------------------------------- keyboard
  document.addEventListener('keydown', (event) => {
    const target = event.target as HTMLElement | null;
    const typing = target?.tagName === 'INPUT' || target?.tagName === 'TEXTAREA' || target?.isContentEditable;
    if (event.key === '/' && !typing && input) {
      event.preventDefault();
      input.focus();
      return;
    }
    if (event.key === 'Escape' && hud.alertOpen) {
      hud.hideAlert();
      setOrb('idle');
    }
  });

  // -------------------------------------------------------------------- alert
  // Test/automation seam: any same-page code can raise the alert UI without a
  // camera. Used by the Playwright suite; harmless in production.
  window.addEventListener('kira:alert', (event) => {
    const detail = (event as CustomEvent<{ event?: CameraEvent; spoken?: string }>).detail;
    if (!detail?.event) return;
    showCameraAlert(detail.event, detail.spoken);
  });

  document.getElementById('alert-dismiss')?.addEventListener('click', () => {
    hud.hideAlert();
    setOrb('idle');
  });

  document.getElementById('alert-announce')?.addEventListener('click', async () => {
    if (!lastAlert?.spoken_to) return;
    try {
      await backend.callService('assist_satellite', 'announce', {
        entity_id: lastAlert.spoken_to,
        message: lastAlert.spoken || lastAlert.description || 'Someone is at the front door.',
      });
      sound.play('ok');
    } catch (error) {
      console.warn('[kira] could not repeat the alert', error);
    }
  });

  // --------------------------------------------------------------- toggles
  const soundButton = document.getElementById('sound-toggle') as HTMLButtonElement | null;
  soundButton?.addEventListener('click', () => {
    sound.setMuted(!sound.isMuted);
    hud.toggleSoundLabel(sound.isMuted);
    if (!sound.isMuted) sound.play('ok');
  });

  const powerButton = document.getElementById('power-toggle') as HTMLButtonElement | null;
  const setLowPower = (next: boolean) => {
    document.documentElement.dataset.power = next ? 'low' : 'high';
    powerButton?.setAttribute('aria-pressed', String(next));
    if (powerButton) powerButton.textContent = next ? 'Low power · on' : 'Low power';
    orb?.setLowPower(next);
    try {
      localStorage.setItem('kira.lowPower', next ? '1' : '0');
    } catch {
      /* ignore */
    }
  };
  powerButton?.addEventListener('click', () => {
    setLowPower(document.documentElement.dataset.power !== 'low');
  });

  // Restore the tablet's own choice in both directions. Clicking the button
  // here would toggle a panel that already booted low back to high.
  try {
    const stored = localStorage.getItem('kira.lowPower');
    if (stored === '1') setLowPower(true);
    else if (stored === '0') setLowPower(false);
  } catch {
    /* ignore */
  }

  powerButton?.setAttribute(
    'aria-pressed',
    String(document.documentElement.dataset.power === 'low'),
  );

  await animatedBoot(sound);
}

void start();
