/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // ── Brand ──────────────────────────────────────────────────────────
        brand: {
          DEFAULT: '#00d4aa',
          dark: '#009e7e',
        },
        // ── Surfaces ───────────────────────────────────────────────────────
        base: '#070b10',      // full-page background
        surface: '#0c1219',   // card / panel surface
        // ── Text ───────────────────────────────────────────────────────────
        muted: '#8895a7',
        footer: '#4e5f72',
        // ── Crisis score categories ────────────────────────────────────────
        crisis: {
          stable:   '#22c55e',   // 0–29   Stable
          strained: '#f59e0b',   // 30–49  Strained
          risk:     '#f97316',   // 50–69  At Risk
          acute:    '#ef4444',   // 70–100 Acute Crisis
        },
      },
      fontFamily: {
        sans: ['Segoe UI', 'system-ui', 'sans-serif'],
      },
      borderRadius: {
        card: '12px',
      },
      keyframes: {
        'fade-in': {
          from: { opacity: '0', transform: 'translateY(8px)' },
          to:   { opacity: '1', transform: 'translateY(0)' },
        },
      },
      animation: {
        'fade-in': 'fade-in 0.25s ease-out',
      },
    },
  },
  plugins: [],
};
