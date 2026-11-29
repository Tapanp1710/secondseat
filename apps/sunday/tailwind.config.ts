import type { Config } from 'tailwindcss';

// Kaira design tokens (docs/hackathon/ui-review/DESIGN_SYSTEM.md). Colours keep the original Kaira identity: deep ink, the
// "glow" azure accent, amber = waiting for the owner, green = done/verified, red = error. Surfaces are glass levels defined
// in app/globals.css (.k-nav, .k-panel, .k-float, .k-pop, .k-inset); never stack glass on glass.
const config: Config = {
  content: ['./app/**/*.{ts,tsx}', './components/**/*.{ts,tsx}', './lib/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: { 950: '#05070b', 900: '#080b11', 850: '#0d1118', 800: '#131823', 700: '#1d2432', 600: '#2b3344' },
        fog: { 100: '#edf0f6', 200: '#d3d8e3', 300: '#aeb5c6', 500: '#7c8498', 600: '#5b6377' },
        glow: { DEFAULT: '#82a7ff', soft: '#adc4ff', deep: '#4f74d6' },
        amberx: '#eab35a',
        redx: '#f0786f',
        okx: '#62d0a2',
      },
      fontFamily: {
        sans: ['var(--font-sans)', 'system-ui', '-apple-system', 'Segoe UI', 'Noto Sans', 'Noto Sans Telugu', 'Noto Sans Devanagari', 'sans-serif'],
      },
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem', letterSpacing: '0.01em' }],
      },
      borderRadius: { k: '14px', 'k-lg': '18px', 'k-sm': '10px' },
      transitionTimingFunction: { k: 'cubic-bezier(.2,.7,.2,1)' },
      transitionDuration: { k: '180ms' },
    },
  },
  plugins: [],
};
export default config;
