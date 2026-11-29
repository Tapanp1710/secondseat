import { describe, expect, it } from 'vitest';
import { ORB_STATES } from '../lib/orbState';
import {
  clampLevel, frameInterval, isMotionless, levelBucket, levelToScale, MAX_LEVEL_SCALE, smoothLevel, stateParams,
} from '../lib/orbVisual';

describe('clampLevel', () => {
  it('maps invalid values into 0..1', () => {
    expect(clampLevel(NaN)).toBe(0);
    expect(clampLevel(Infinity)).toBe(0);
    expect(clampLevel(-Infinity)).toBe(0);
    expect(clampLevel(-0.5)).toBe(0);
    expect(clampLevel(1.7)).toBe(1);
    expect(clampLevel(undefined)).toBe(0);
    expect(clampLevel('0.5')).toBe(0);
    expect(clampLevel(0.42)).toBe(0.42);
  });
});

describe('smoothLevel', () => {
  const run = (from: number, to: number, seconds: number, dt: number) => {
    let v = from;
    for (let t = 0; t < seconds - 1e-9; t += dt) v = smoothLevel(v, to, dt);
    return v;
  };
  it('converges to the target without overshoot', () => {
    let v = 0;
    for (let i = 0; i < 300; i++) {
      v = smoothLevel(v, 0.8, 1 / 60);
      expect(v).toBeLessThanOrEqual(0.8);
    }
    expect(v).toBeCloseTo(0.8, 3);
    for (let i = 0; i < 600; i++) {
      v = smoothLevel(v, 0.1, 1 / 60);
      expect(v).toBeGreaterThanOrEqual(0.1);
    }
    expect(v).toBeCloseTo(0.1, 3);
  });
  it('attacks faster than it releases', () => {
    const up = smoothLevel(0, 1, 0.05);      // fraction of the way after 50 ms rising
    const down = 1 - smoothLevel(1, 0, 0.05); // fraction of the way after 50 ms falling
    expect(up).toBeGreaterThan(down);
  });
  it('is roughly frame-rate independent', () => {
    const at30 = run(0, 1, 0.2, 1 / 30);
    const at60 = run(0, 1, 0.2, 1 / 60);
    const at144 = run(0, 1, 0.2, 1 / 144);
    expect(Math.abs(at30 - at60)).toBeLessThan(0.02);
    expect(Math.abs(at60 - at144)).toBeLessThan(0.02);
  });
  it('ignores invalid dt and inputs', () => {
    expect(smoothLevel(0.5, 1, NaN)).toBe(0.5);
    expect(smoothLevel(0.5, 1, -1)).toBe(0.5);
    expect(smoothLevel(NaN, NaN, 0.1)).toBe(0);
  });
});

describe('levelToScale', () => {
  it('is monotonic and bounded', () => {
    let prev = levelToScale(0);
    expect(prev).toBe(1);
    for (let l = 0.05; l <= 1.0001; l += 0.05) {
      const s = levelToScale(l);
      expect(s).toBeGreaterThanOrEqual(prev);
      expect(s).toBeLessThanOrEqual(MAX_LEVEL_SCALE);
      prev = s;
    }
    expect(levelToScale(5)).toBe(MAX_LEVEL_SCALE);
    expect(levelToScale(NaN)).toBe(1);
  });
  it('levelBucket is coarse', () => {
    expect(new Set([0, 0.1, 0.3, 0.5, 0.7, 0.9, 1].map(levelBucket)).size).toBeLessThanOrEqual(5);
  });
});

describe('stateParams', () => {
  it('exists for every orb state', () => {
    for (const s of ORB_STATES) {
      const p = stateParams(s);
      expect(p).toBeTruthy();
      expect(p.palette.body).toHaveLength(3);
    }
  });
  it('uses distinct palettes for error / success / confirmation groups', () => {
    const key = (s: Parameters<typeof stateParams>[0]) => stateParams(s).palette.body.join(',');
    const bad = [key('error'), key('permission_denied')];
    const good = [key('approved'), key('applied')];
    const amber = key('confirmation');
    for (const b of bad) {
      expect(good).not.toContain(b);
      expect(b).not.toBe(amber);
    }
    for (const g of good) expect(g).not.toBe(amber);
    // red dominant for errors, green dominant for success
    for (const s of ['error', 'permission_denied'] as const) {
      const [r, g] = stateParams(s).palette.body;
      expect(r).toBeGreaterThan(g);
    }
    for (const s of ['approved', 'applied'] as const) {
      const [r, g] = stateParams(s).palette.body;
      expect(g).toBeGreaterThan(r);
    }
  });
  it('uses shape glyphs/rings so colour is not the only signal', () => {
    expect(stateParams('permission_denied').glyph).toBe('mic_slash');
    expect(stateParams('error').glyph).toBe('warning');
    expect(stateParams('approved').glyph).toBe('check');
    expect(stateParams('paused').glyph).toBe('pause');
    const rings = new Set(ORB_STATES.map((s) => stateParams(s).ring));
    expect(rings.size).toBe(ORB_STATES.length);
  });
  it('only listening is audio reactive', () => {
    for (const s of ORB_STATES) expect(stateParams(s).audioReactive).toBe(s === 'listening');
  });
  it('targets fewer fps when idle than when listening', () => {
    expect(stateParams('idle').targetFps).toBeLessThan(stateParams('listening').targetFps);
    expect(stateParams('listening').targetFps).toBeLessThanOrEqual(60);
    for (const s of ['idle', 'applied', 'confirmation'] as const) {
      expect(stateParams(s).targetFps).toBeGreaterThanOrEqual(20);
      expect(stateParams(s).targetFps).toBeLessThanOrEqual(24);
    }
    expect(stateParams('paused').targetFps).toBe(0);
    expect(frameInterval(0)).toBe(Infinity);
  });
});

describe('isMotionless', () => {
  it('is true for paused and permission_denied', () => {
    expect(isMotionless('paused', false)).toBe(true);
    expect(isMotionless('permission_denied', false)).toBe(true);
    expect(isMotionless('listening', false)).toBe(false);
    expect(isMotionless('idle', false)).toBe(false);
  });
  it('is true for every state under reduced motion', () => {
    for (const s of ORB_STATES) expect(isMotionless(s, true)).toBe(true);
  });
  it('motionless states have zero target fps', () => {
    for (const s of ORB_STATES) if (isMotionless(s, false)) expect(stateParams(s).targetFps).toBe(0);
  });
});
