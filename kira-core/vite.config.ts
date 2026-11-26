import { defineConfig, type Plugin } from 'vite';

// The panel is served from a plain static container (nginx) in production and
// from `vite dev` while working on it. `base: './'` keeps the bundle portable:
// it works at /, at /kira/, and from a file:// tablet kiosk.
const extraHosts = (process.env.VITE_ALLOWED_HOSTS || '')
  .split(',')
  .map((h) => h.trim())
  .filter(Boolean);

// ---------------------------------------------------------------- dev bridge
// Development only. `server.proxy` and the plugin below exist in `vite dev` and
// are inert in `vite build`; production talks to the bridge at an absolute
// KIRA_BRIDGE_URL written into /config.json by the container entrypoint.
const bridgeTarget = (process.env.KIRA_BRIDGE_DEV_URL || 'http://127.0.0.1:8765').replace(/\/+$/, '');

/**
 * Serves a development /config.json without putting a token in the repository.
 *
 * The bridge requires a bearer token even on localhost. `vite dev` normally has
 * no config.json, which leaves the panel in mock mode with every layer endpoint
 * unreachable. Start the dev bridge with the same KIRA_DEV_BRIDGE_TOKEN and the
 * Library and Social panels talk to it through the proxy below.
 */
function devBridgeConfig(): Plugin {
  return {
    name: 'kira-dev-bridge-config',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use('/config.json', (_req, res) => {
        res.setHeader('Content-Type', 'application/json');
        res.setHeader('Cache-Control', 'no-store');
        res.end(
          JSON.stringify({
            // Empty means same-origin: the dev proxy forwards /api and /ws.
            bridgeUrl: '',
            bridgeToken: process.env.KIRA_DEV_BRIDGE_TOKEN || '',
            // The house panel still uses mock HA state; only the optional
            // layers (net, library, social, music) hit the real bridge.
            mock: true,
          }),
        );
      });
    },
  };
}

export default defineConfig({
  base: './',
  plugins: [devBridgeConfig()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    // Vite 6 also reads __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS. Either works;
    // never use `true` here.
    allowedHosts: extraHosts.length ? extraHosts : undefined,
    proxy: {
      '/api': { target: bridgeTarget, changeOrigin: false },
      '/ws': { target: bridgeTarget.replace(/^http/, 'ws'), ws: true },
    },
  },
  build: {
    target: 'es2020',
    assetsInlineLimit: 6144,
    sourcemap: false,
  },
});
