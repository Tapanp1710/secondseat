'use client';
import { useEffect, useRef } from 'react';
import type { OrbState } from '@/lib/orbState';

export type { OrbState };

const PALETTE: Record<OrbState, { a: [number, number, number]; b: [number, number, number] }> = {
  idle: { a: [122, 162, 255], b: [70, 92, 170] },
  listening: { a: [140, 190, 255], b: [80, 130, 235] },
  processing: { a: [160, 140, 255], b: [90, 110, 230] },
  speaking: { a: [130, 210, 230], b: [80, 140, 220] },
  confirmation: { a: [242, 178, 76], b: [200, 110, 40] },
  error: { a: [239, 106, 106], b: [160, 50, 60] },
};

const LABEL: Record<OrbState, string> = {
  idle: 'Sunday is idle',
  listening: 'Sunday is listening',
  processing: 'Sunday is working',
  speaking: 'Sunday is speaking',
  confirmation: 'Sunday needs your confirmation',
  error: 'Sunday has an error',
};

const rgba = (c: [number, number, number], a: number) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
const mix = (a: [number, number, number], b: [number, number, number], t: number): [number, number, number] =>
  [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];

/** Animated orb. `state` is always supplied by the caller; the orb never invents activity. */
export function Orb({ state, level = 0, size = 220, className = '' }: { state: OrbState; level?: number; size?: number; className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const live = useRef({ state, level });
  live.current.state = state;
  live.current.level = level;

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const dpr = Math.min(2, typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1);
    canvas.width = Math.round(size * dpr);
    canvas.height = Math.round(size * dpr);
    const reduce = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

    let raf = 0;
    const lastState: OrbState = live.current.state;
    let ca: [number, number, number] = [...PALETTE[lastState].a];
    let cb: [number, number, number] = [...PALETTE[lastState].b];
    let lvl = 0;
    let glow = 0.25;
    const t0 = performance.now();
    let lastT = t0;

    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - lastT) / 1000);
      lastT = now;
      const t = reduce ? 0 : (now - t0) / 1000;
      const { state: st, level: rawLevel } = live.current;
      const target = PALETTE[st];
      const k = reduce ? 1 : Math.min(1, dt * 6);
      ca = mix(ca, target.a, k);
      cb = mix(cb, target.b, k);
      const wantLvl = reduce ? 0 : st === 'listening' || st === 'speaking' ? Math.max(0, Math.min(1, rawLevel)) : 0;
      lvl += (wantLvl - lvl) * Math.min(1, dt * 12);
      const wantGlow = st === 'idle' ? 0.22 : st === 'error' ? 0.5 : st === 'confirmation' ? 0.55 : st === 'listening' ? 0.4 + lvl * 0.5 : 0.45;
      glow += (wantGlow - glow) * Math.min(1, dt * 5);

      const w = canvas.width;
      const c = w / 2;
      const base = w * 0.26;
      ctx.clearRect(0, 0, w, w);

      let r = base;
      if (st === 'idle') r = base * (1 + 0.025 * Math.sin(t * 0.9));
      else if (st === 'listening') r = base * (1.02 + 0.2 * lvl + 0.015 * Math.sin(t * 1.6));
      else if (st === 'confirmation') r = base * (1.03 + 0.04 * Math.sin(t * 2.2));
      else if (st === 'error') r = base * (1 + 0.015 * Math.sin(t * 3));
      else r = base * 1.02;

      // outer halo
      const haloR = r * (2.1 + (st === 'listening' ? lvl * 0.9 : 0));
      const halo = ctx.createRadialGradient(c, c, r * 0.6, c, c, haloR);
      halo.addColorStop(0, rgba(ca, glow * 0.55));
      halo.addColorStop(1, rgba(ca, 0));
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(c, c, haloR, 0, Math.PI * 2);
      ctx.fill();

      // body path (wavy when speaking)
      ctx.save();
      ctx.beginPath();
      const steps = 96;
      for (let i = 0; i <= steps; i++) {
        const a = (i / steps) * Math.PI * 2;
        let rr = r;
        if (st === 'speaking') rr = r * (1 + (0.04 + 0.12 * lvl) * Math.sin(a * 5 + t * 6) * Math.cos(a * 2 - t * 2.4));
        const x = c + Math.cos(a) * rr;
        const y = c + Math.sin(a) * rr;
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.clip();

      const body = ctx.createRadialGradient(c - r * 0.35, c - r * 0.4, r * 0.1, c, c, r * 1.25);
      body.addColorStop(0, rgba(mix(ca, [255, 255, 255], 0.35), 0.95));
      body.addColorStop(0.55, rgba(ca, 0.85));
      body.addColorStop(1, rgba(cb, 0.9));
      ctx.fillStyle = body;
      ctx.fillRect(0, 0, w, w);

      // flowing internal gradient: always slow drift; fast rotation while processing
      const spin = st === 'processing' ? t * 1.8 : t * 0.15;
      const g = ctx.createLinearGradient(c + Math.cos(spin) * r, c + Math.sin(spin) * r, c - Math.cos(spin) * r, c - Math.sin(spin) * r);
      const strength = st === 'processing' ? 0.65 : 0.18;
      g.addColorStop(0, rgba(mix(ca, [255, 255, 255], 0.6), strength));
      g.addColorStop(0.5, rgba(cb, 0));
      g.addColorStop(1, rgba(mix(cb, [0, 0, 0], 0.3), strength));
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, w, w);
      ctx.restore();

      // rim
      ctx.strokeStyle = rgba(ca, 0.35);
      ctx.lineWidth = Math.max(1, dpr);
      ctx.beginPath();
      ctx.arc(c, c, r * 1.0, 0, Math.PI * 2);
      if (st !== 'speaking') ctx.stroke();

      if (!reduce) raf = requestAnimationFrame(draw);
    };

    if (reduce) {
      draw(t0);
      // redraw once per state/level change with no motion
      const id = window.setInterval(() => draw(performance.now()), 400);
      return () => window.clearInterval(id);
    }
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size]);

  return (
    <canvas
      ref={ref}
      role="img"
      aria-label={LABEL[state]}
      data-orb-state={state}
      className={className}
      style={{ width: size, height: size, maxWidth: '100%' }}
    />
  );
}
