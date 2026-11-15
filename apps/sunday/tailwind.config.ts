import type { Config } from 'tailwindcss';
const config: Config = {
  content: ['./app/**/*.{ts,tsx}', './components/**/*.{ts,tsx}', './lib/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: { 950: '#07080b', 900: '#0b0d12', 850: '#10131a', 800: '#161a23', 700: '#222735', 600: '#323849' },
        fog: { 100: '#e9ecf3', 300: '#b4bacb', 500: '#7e869b', 600: '#5d657a' },
        glow: { DEFAULT: '#7aa2ff', soft: '#a9c1ff' },
        amberx: '#f2b24c',
        redx: '#ef6a6a',
        okx: '#5fd0a0',
      },
      fontFamily: { sans: ['system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'Helvetica Neue', 'Arial', 'sans-serif'] },
    },
  },
  plugins: [],
};
export default config;
