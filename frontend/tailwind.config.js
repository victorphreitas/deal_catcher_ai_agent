/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // ── Brand accent — Indigo (premium PE/FinTech) ─────────────────────
        brand: {
          DEFAULT: '#818cf8',   // indigo-400 — readable on slate-950 canvas
          dark:    '#6366f1',   // indigo-500 — button backgrounds
        },
        // ── Canvas hierarchy — slate spectrum ──────────────────────────────
        base:    '#020617',   // slate-950  — page canvas
        surface: '#0f172a',   // slate-900  — panels / sidebars
        panel:   '#1e293b',   // slate-800  — elevated input surfaces
        // ── Text ───────────────────────────────────────────────────────────
        muted:   '#94a3b8',   // slate-400
        footer:  '#64748b',   // slate-500
        // ── Crisis scoring ─────────────────────────────────────────────────
        crisis: {
          stable:   '#22c55e',   // green-500
          strained: '#f59e0b',   // amber-500
          risk:     '#f97316',   // orange-500
          acute:    '#ef4444',   // red-500
        },
      },
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'Fira Code', 'ui-monospace', 'Menlo', 'monospace'],
      },
      borderRadius: {
        card: '6px',
      },
      keyframes: {
        'fade-in': {
          from: { opacity: '0', transform: 'translateY(4px)' },
          to:   { opacity: '1', transform: 'translateY(0)' },
        },
        'slide-down': {
          from: { opacity: '0', transform: 'translateY(-8px)' },
          to:   { opacity: '1', transform: 'translateY(0)' },
        },
        'slide-up': {
          from: { opacity: '0', transform: 'translate(-50%, 12px)' },
          to:   { opacity: '1', transform: 'translate(-50%, 0)' },
        },
      },
      animation: {
        'fade-in':    'fade-in 0.18s ease-out',
        'slide-down': 'slide-down 0.18s ease-out',
        'slide-up':   'slide-up 0.2s ease-out',
      },
    },
  },
  plugins: [],
};
