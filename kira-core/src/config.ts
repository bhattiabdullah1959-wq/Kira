/**
 * Runtime configuration.
 *
 * Nothing is baked into the bundle: the container entrypoint writes
 * `/config.json` from environment variables at start-up. If that file is
 * missing (plain `vite dev`, or a fresh copy opened on a tablet), the panel
 * runs in mock mode so it still renders and can be tested headlessly.
 */

export interface KiraConfig {
  haUrl: string;
  haToken: string;
  bridgeUrl: string;
  /** Bearer token for the bridge (the same KIRA_TOKEN the services use). */
  bridgeToken: string;
  jellyfinUrl: string;
  /** The room this panel is mounted in, e.g. "kitchen". Empty = no room set. */
  room: string;
  lowPower: boolean;
  mock: boolean;
}

const FALLBACK: KiraConfig = {
  haUrl: '',
  haToken: '',
  bridgeUrl: '',
  bridgeToken: '',
  jellyfinUrl: '',
  room: '',
  lowPower: false,
  mock: true,
};

declare global {
  interface Window {
    KIRA_CONFIG?: Partial<KiraConfig>;
  }
}

function normalize(raw: Partial<KiraConfig> | null | undefined): KiraConfig {
  if (!raw) return { ...FALLBACK };
  const haUrl = (raw.haUrl || '').replace(/\/+$/, '');
  const bridgeUrl = (raw.bridgeUrl || '').replace(/\/+$/, '');
  const hasHa = Boolean(haUrl && raw.haToken);
  return {
    haUrl,
    haToken: raw.haToken || '',
    bridgeUrl,
    bridgeToken: raw.bridgeToken || '',
    jellyfinUrl: (raw.jellyfinUrl || '').replace(/\/+$/, ''),
    room: (raw.room || '').trim().toLowerCase(),
    lowPower: Boolean(raw.lowPower),
    // Mock unless we have a real Home Assistant AND a bridge to talk to.
    mock: raw.mock ?? !(hasHa && bridgeUrl),
  };
}

export async function loadConfig(): Promise<KiraConfig> {
  const config = await readConfig();
  // ?room=kitchen pins the room on a tablet without rebuilding its config.json.
  const fromUrl = (new URLSearchParams(window.location.search).get('room') || '')
    .trim()
    .toLowerCase();
  return fromUrl ? { ...config, room: fromUrl } : config;
}

async function readConfig(): Promise<KiraConfig> {
  if (window.KIRA_CONFIG) return normalize(window.KIRA_CONFIG);
  try {
    const resp = await fetch('./config.json', { cache: 'no-store' });
    if (!resp.ok) return { ...FALLBACK };
    return normalize((await resp.json()) as Partial<KiraConfig>);
  } catch {
    return { ...FALLBACK };
  }
}

export function lowPowerRequested(config: KiraConfig): boolean {
  if (config.lowPower) return true;
  const params = new URLSearchParams(window.location.search);
  if (params.get('lowpower') === '1') return true;
  const cores = navigator.hardwareConcurrency || 8;
  return cores <= 4;
}
