// Pure maths and per-state visual parameters for <Orb>. No DOM access here, so it is unit-testable in node.
import type { OrbState } from './orbState';

export type RGB = readonly [number, number, number];

export type OrbPalette = {
  core: RGB;    // hot highlight at the centre / specular
  body: RGB;    // mid body of the sphere
  rim: RGB;     // rim light, halo and rings
  shadow: RGB;  // inner shadow towards the far edge
};

/** Ring / overlay style drawn around the sphere. Each state has its own so colour is never the only signal. */
export type OrbRingStyle =
  | 'concentric'   // idle: faint still rings that breathe
  | 'pulse'        // requesting_permission: one ring expanding outward
  | 'waveform'     // listening: thin waveform ring + particles driven by the audio level
  | 'still'        // paused: one dim static ring
  | 'orbit'        // processing: orbiting comet arcs
  | 'ripple'       // understanding: settling waves outward
  | 'pending'      // confirmation: solid halo ring + dashed outer ring
  | 'burst'        // approved: one burst ring, then a steady ring
  | 'calm'         // applied: thin double ring
  | 'broken'       // permission_denied: ring with gaps
  | 'warning'      // error: broken ring with a gentle flicker
  | 'voice';       // speaking (voice agent only): sound-wave arcs pulsing outward on both sides

export type OrbGlyph = 'none' | 'mic' | 'pause' | 'check' | 'mic_slash' | 'warning';

export type OrbStateParams = {
  palette: OrbPalette;
  breathSpeed: number;   // rad/s of the breathing sine
  breathAmp: number;     // fraction of radius
  spinSpeed: number;     // rad/s of orbiting elements (processing comet, etc.)
  flowSpeed: number;     // rad/s of the internal energy blobs
  glow: number;          // 0..1 halo intensity
  ring: OrbRingStyle;
  glyph: OrbGlyph;
  motion: boolean;       // false: draw once, no animation loop
  audioReactive: boolean;
  targetFps: number;     // 0 for motionless states
};

const BLUE: OrbPalette = { core: [214, 228, 255], body: [122, 162, 255], rim: [169, 193, 255], shadow: [28, 40, 92] };
const LISTEN: OrbPalette = { core: [226, 240, 255], body: [110, 170, 255], rim: [140, 205, 255], shadow: [24, 46, 110] };
const NEUTRAL: OrbPalette = { core: [226, 230, 240], body: [150, 160, 188], rim: [180, 186, 203], shadow: [40, 44, 60] };
const MUTED: OrbPalette = { core: [170, 176, 192], body: [93, 101, 122], rim: [126, 134, 155], shadow: [22, 26, 35] };
const VIOLET: OrbPalette = { core: [230, 222, 255], body: [150, 136, 255], rim: [180, 170, 255], shadow: [40, 30, 100] };
const TEAL: OrbPalette = { core: [220, 246, 255], body: [110, 190, 235], rim: [150, 220, 245], shadow: [20, 60, 90] };
const AMBER: OrbPalette = { core: [255, 236, 200], body: [242, 178, 76], rim: [255, 204, 120], shadow: [110, 52, 16] };
const GREEN_BRIGHT: OrbPalette = { core: [224, 255, 238], body: [95, 208, 160], rim: [140, 232, 190], shadow: [16, 80, 56] };
const GREEN_CALM: OrbPalette = { core: [200, 236, 220], body: [80, 176, 138], rim: [118, 200, 166], shadow: [14, 60, 44] };
const RED: OrbPalette = { core: [255, 214, 214], body: [239, 106, 106], rim: [255, 140, 140], shadow: [96, 20, 30] };
const RED_DEEP: OrbPalette = { core: [255, 200, 196], body: [214, 78, 86], rim: [239, 106, 106], shadow: [80, 14, 24] };

const PARAMS: Record<OrbState, OrbStateParams> = {
  speaking: { palette: TEAL, breathSpeed: 2.2, breathAmp: 0.03, spinSpeed: 0, flowSpeed: 0.6, glow: 0.52, ring: 'voice', glyph: 'none', motion: true, audioReactive: false, targetFps: 48 },
  idle: { palette: BLUE, breathSpeed: 0.9, breathAmp: 0.025, spinSpeed: 0, flowSpeed: 0.18, glow: 0.3, ring: 'concentric', glyph: 'none', motion: true, audioReactive: false, targetFps: 24 },
  requesting_permission: { palette: NEUTRAL, breathSpeed: 1.2, breathAmp: 0.012, spinSpeed: 0, flowSpeed: 0.2, glow: 0.32, ring: 'pulse', glyph: 'mic', motion: true, audioReactive: false, targetFps: 30 },
  listening: { palette: LISTEN, breathSpeed: 1.6, breathAmp: 0.02, spinSpeed: 0.4, flowSpeed: 0.45, glow: 0.48, ring: 'waveform', glyph: 'none', motion: true, audioReactive: true, targetFps: 60 },
  paused: { palette: MUTED, breathSpeed: 0, breathAmp: 0, spinSpeed: 0, flowSpeed: 0, glow: 0.12, ring: 'still', glyph: 'pause', motion: false, audioReactive: false, targetFps: 0 },
  processing: { palette: VIOLET, breathSpeed: 1.4, breathAmp: 0.01, spinSpeed: 2.4, flowSpeed: 1.1, glow: 0.45, ring: 'orbit', glyph: 'none', motion: true, audioReactive: false, targetFps: 60 },
  understanding: { palette: TEAL, breathSpeed: 1.1, breathAmp: 0.015, spinSpeed: 0, flowSpeed: 0.5, glow: 0.42, ring: 'ripple', glyph: 'none', motion: true, audioReactive: false, targetFps: 48 },
  confirmation: { palette: AMBER, breathSpeed: 1.0, breathAmp: 0.008, spinSpeed: 0.12, flowSpeed: 0.15, glow: 0.55, ring: 'pending', glyph: 'none', motion: true, audioReactive: false, targetFps: 24 },
  approved: { palette: GREEN_BRIGHT, breathSpeed: 0.8, breathAmp: 0.01, spinSpeed: 0, flowSpeed: 0.2, glow: 0.55, ring: 'burst', glyph: 'check', motion: true, audioReactive: false, targetFps: 40 },
  applied: { palette: GREEN_CALM, breathSpeed: 0.6, breathAmp: 0.012, spinSpeed: 0, flowSpeed: 0.1, glow: 0.3, ring: 'calm', glyph: 'check', motion: true, audioReactive: false, targetFps: 20 },
  permission_denied: { palette: RED_DEEP, breathSpeed: 0, breathAmp: 0, spinSpeed: 0, flowSpeed: 0, glow: 0.3, ring: 'broken', glyph: 'mic_slash', motion: false, audioReactive: false, targetFps: 0 },
  error: { palette: RED, breathSpeed: 0.7, breathAmp: 0.006, spinSpeed: 0, flowSpeed: 0.12, glow: 0.42, ring: 'warning', glyph: 'warning', motion: true, audioReactive: false, targetFps: 24 },
};

export function stateParams(state: OrbState): OrbStateParams {
  return PARAMS[state] ?? PARAMS.idle;
}

/** No continuous movement: paused/permission_denied always; every state under reduced motion. */
export function isMotionless(state: OrbState, reduced: boolean): boolean {
  return reduced || !stateParams(state).motion;
}

/** Any input to a 0..1 level. NaN, Infinity, negatives and non-numbers become 0; >1 becomes 1. */
export function clampLevel(x: unknown): number {
  if (typeof x !== 'number' || !Number.isFinite(x) || x <= 0) return 0;
  return x >= 1 ? 1 : x;
}

/** Frame-rate independent exponential smoothing: fast attack when rising, slower release when falling.
 * attack/release are rates in 1/s. Never overshoots the target. */
export function smoothLevel(prev: number, target: number, dtSeconds: number, attack = 18, release = 5): number {
  const p = clampLevel(prev);
  const t = clampLevel(target);
  const dt = Number.isFinite(dtSeconds) && dtSeconds > 0 ? Math.min(dtSeconds, 0.5) : 0;
  const rate = t > p ? attack : release;
  const k = 1 - Math.exp(-Math.max(0, rate) * dt);
  return p + (t - p) * k;
}

export const MAX_LEVEL_SCALE = 1.16;

/** Sphere radius multiplier for an audio level: 1 at silence, MAX_LEVEL_SCALE at full level, monotonic. */
export function levelToScale(level: number): number {
  return 1 + (MAX_LEVEL_SCALE - 1) * Math.sqrt(clampLevel(level));
}

/** Coarse level bucket (0..4) used to limit reduced-motion redraws to threshold crossings. */
export function levelBucket(level: number): number {
  return Math.round(clampLevel(level) * 4);
}

/** Minimum ms between frames for a target fps (Infinity when the state does not animate). */
export function frameInterval(fps: number): number {
  return fps > 0 ? 1000 / fps : Infinity;
}

export function mixRGB(a: RGB, b: RGB, t: number): [number, number, number] {
  const k = t <= 0 ? 0 : t >= 1 ? 1 : t;
  return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
}

export function rgba(c: RGB, a: number): string {
  const al = a <= 0 ? 0 : a >= 1 ? 1 : a;
  return `rgba(${Math.round(c[0])},${Math.round(c[1])},${Math.round(c[2])},${al.toFixed(3)})`;
}
