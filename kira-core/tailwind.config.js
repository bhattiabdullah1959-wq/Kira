/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,css}'],
  theme: {
    extend: {
      // Every colour here points at a token in src/theme/tokens.css.
      // One theme file; no raw hex in components.
      colors: {
        void: 'rgb(var(--k-void-rgb) / <alpha-value>)',
        panel: 'rgb(var(--k-panel-rgb) / <alpha-value>)',
        ink: 'rgb(var(--k-ink-rgb) / <alpha-value>)',
        dim: 'rgb(var(--k-dim-rgb) / <alpha-value>)',
        ghost: 'rgb(var(--k-ghost-rgb) / <alpha-value>)',
        core: 'rgb(var(--k-core-rgb) / <alpha-value>)',
        edge: 'rgb(var(--k-edge-rgb) / <alpha-value>)',
        alert: 'rgb(var(--k-alert-rgb) / <alpha-value>)',
        warn: 'rgb(var(--k-warn-rgb) / <alpha-value>)',
        good: 'rgb(var(--k-good-rgb) / <alpha-value>)',
        // Semantic aliases: use these where the meaning matters (C10, C13).
        online: 'rgb(var(--k-online-rgb) / <alpha-value>)',
        offline: 'rgb(var(--k-offline-rgb) / <alpha-value>)',
        chip: 'rgb(var(--k-chip-surface-rgb) / <alpha-value>)',
      },
      fontFamily: {
        display: ['Orbitron', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        sans: ['Rajdhani', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      letterSpacing: {
        hud: '0.18em',
        wide2: '0.32em',
      },
      boxShadow: {
        panel: '0 0 0 1px rgb(var(--k-edge-rgb) / 0.25), inset 0 0 40px rgb(var(--k-core-rgb) / 0.04)',
        core: '0 0 24px rgb(var(--k-core-rgb) / 0.35)',
      },
    },
  },
  plugins: [],
};
