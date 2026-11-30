'use client';
import { useEffect, useRef, useState } from 'react';
import { ORB_LABEL, ORB_STATUS_TEXT, type OrbState } from '@/lib/orbState';
import {
  clampLevel, frameInterval, isMotionless, levelBucket, levelToScale, mixRGB, rgba, smoothLevel, stateParams,
  type OrbGlyph, type OrbPalette, type RGB,
} from '@/lib/orbVisual';

export type { OrbState };

export type OrbProps = {
  state: OrbState;
  level?: number;
  levelSource?: () => number;
  size?: number;
  className?: string;
  statusText?: string;
  showStatus?: boolean;
  reducedMotion?: boolean;
};

const TAU = Math.PI * 2;
const WHITE: RGB = [255, 255, 255];
type Pal = { core: [number, number, number]; body: [number, number, number]; rim: [number, number, number]; shadow: [number, number, number] };
const copyPal = (p: OrbPalette): Pal => ({ core: [...p.core], body: [...p.body], rim: [...p.rim], shadow: [...p.shadow] });

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReduced(mq.matches);
    const on = (e: MediaQueryListEvent) => setReduced(e.matches);
    if (mq.addEventListener) mq.addEventListener('change', on);
    else mq.addListener(on);
    return () => {
      if (mq.removeEventListener) mq.removeEventListener('change', on);
      else mq.removeListener(on);
    };
  }, []);
  return reduced;
}

function drawGlyph(ctx: CanvasRenderingContext2D, glyph: OrbGlyph, c: number, r: number, alpha: number, ink: RGB) {
  if (glyph === 'none') return;
  const s = r * 0.42;
  ctx.save();
  ctx.translate(c, c);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.strokeStyle = rgba(ink, alpha);
  ctx.fillStyle = rgba(ink, alpha);
  ctx.lineWidth = Math.max(1.5, s * 0.14);
  ctx.shadowColor = 'rgba(0,0,0,0.35)';
  ctx.shadowBlur = s * 0.25;
  const mic = () => {
    const w = s * 0.42, h = s * 0.8, top = -s * 0.62;
    ctx.beginPath();
    ctx.moveTo(-w / 2, top + w / 2);
    ctx.arc(0, top + w / 2, w / 2, Math.PI, 0);
    ctx.lineTo(w / 2, top + h - w / 2);
    ctx.arc(0, top + h - w / 2, w / 2, 0, Math.PI);
    ctx.closePath();
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(0, top + h - w * 0.75, w * 1.05, 0.15 * Math.PI, 0.85 * Math.PI);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, top + h + w * 0.32);
    ctx.lineTo(0, s * 0.55);
    ctx.moveTo(-w * 0.6, s * 0.55);
    ctx.lineTo(w * 0.6, s * 0.55);
    ctx.stroke();
  };
  if (glyph === 'mic') mic();
  else if (glyph === 'mic_slash') {
    mic();
    ctx.beginPath();
    ctx.moveTo(-s * 0.62, -s * 0.62);
    ctx.lineTo(s * 0.62, s * 0.62);
    ctx.stroke();
  } else if (glyph === 'pause') {
    const bw = s * 0.22, bh = s * 0.95;
    ctx.fillRect(-s * 0.3 - bw / 2, -bh / 2, bw, bh);
    ctx.fillRect(s * 0.3 - bw / 2, -bh / 2, bw, bh);
  } else if (glyph === 'check') {
    ctx.lineWidth = Math.max(2, s * 0.18);
    ctx.beginPath();
    ctx.moveTo(-s * 0.5, s * 0.02);
    ctx.lineTo(-s * 0.12, s * 0.4);
    ctx.lineTo(s * 0.55, -s * 0.38);
    ctx.stroke();
  } else if (glyph === 'warning') {
    ctx.lineWidth = Math.max(2, s * 0.18);
    ctx.beginPath();
    ctx.moveTo(0, -s * 0.55);
    ctx.lineTo(0, s * 0.18);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(0, s * 0.52, s * 0.1, 0, TAU);
    ctx.fill();
  }
  ctx.restore();
}

/** Luminous pseudo-3D orb (canvas 2D). `state` is always supplied by the caller; the orb never invents activity:
 * listening motion only appears while state === 'listening', and audio only drives it in that state. */
export function Orb({
  state, level, levelSource, size = 220, className = '', statusText, showStatus = false, reducedMotion,
}: OrbProps) {
  const ref = useRef<HTMLCanvasElement>(null);
  const prefReduced = usePrefersReducedMotion();
  const reduced = reducedMotion ?? prefReduced;
  const live = useRef({ state, level, levelSource });
  live.current.state = state;
  live.current.level = level;
  live.current.levelSource = levelSource;
  const kickRef = useRef<() => void>(() => {});

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const px = Math.max(1, Math.round(size * dpr));
    canvas.width = px;
    canvas.height = px;

    let raf = 0;
    let running = false;
    let visible = !document.hidden;
    let onScreen = true;
    let lastDraw = 0;
    let lastT = performance.now();
    const t0 = lastT;
    let drawnState: OrbState | null = null;
    let stateSince = t0;
    let pal: Pal = copyPal(stateParams(live.current.state).palette);
    let lvl = 0;
    let reducedPoll = 0;
    let lastBucket = -1;

    const readLevel = (): { has: boolean; value: number } => {
      const src = live.current.levelSource;
      if (src) {
        try { return { has: true, value: clampLevel(src()) }; } catch { return { has: true, value: 0 }; }
      }
      if (live.current.level !== undefined) return { has: true, value: clampLevel(live.current.level) };
      return { has: false, value: 0 };
    };

    const draw = (now: number, frozen: boolean) => {
      const st = live.current.state;
      const p = stateParams(st);
      if (st !== drawnState) { drawnState = st; stateSince = now; }
      const dt = Math.min(0.1, Math.max(0, (now - lastT) / 1000));
      lastT = now;
      const t = frozen ? 0 : (now - t0) / 1000;
      const age = frozen ? 10 : (now - stateSince) / 1000;

      // colours ease between states while animating; snap when drawing a single static frame
      if (frozen || !p.motion) pal = copyPal(p.palette);
      else {
        const k = 1 - Math.exp(-6 * dt);
        pal = { core: mixRGB(pal.core, p.palette.core, k), body: mixRGB(pal.body, p.palette.body, k), rim: mixRGB(pal.rim, p.palette.rim, k), shadow: mixRGB(pal.shadow, p.palette.shadow, k) };
      }

      // audio level: only ever used while listening
      const lv = p.audioReactive ? readLevel() : { has: false, value: 0 };
      if (frozen) lvl = lv.value;
      else lvl = smoothLevel(lvl, lv.value, dt);
      const reactive = p.audioReactive && lv.has;

      const w = canvas.width;
      const c = w / 2;
      const base = w * 0.27;
      ctx.clearRect(0, 0, w, w);

      let flick = 1;
      if (st === 'error' && !frozen) flick = 0.86 + 0.08 * Math.sin(t * 2.3) + 0.06 * Math.sin(t * 5.1 + 1.3); // gentle, low frequency
      const breathe = frozen ? 0 : Math.sin(t * p.breathSpeed);
      let r = base * (1 + p.breathAmp * breathe);
      if (st === 'listening') r = base * (reactive ? levelToScale(lvl) : 1) * (1 + p.breathAmp * breathe);
      if (st === 'approved' && age < 0.6) r = base * (1 + 0.06 * Math.sin((age / 0.6) * Math.PI));

      // ambient halo / bloom
      const glow = (p.glow + (reactive ? lvl * 0.35 : 0)) * flick * (st === 'idle' ? 0.85 + 0.15 * breathe : 1);
      // the halo always fades out inside the canvas, so it never shows a square edge (even at a loud level)
      const haloR = Math.min(c * 0.98, r * (1.85 + (reactive ? lvl * 0.4 : 0)));
      const halo = ctx.createRadialGradient(c, c, r * 0.7, c, c, haloR);
      halo.addColorStop(0, rgba(pal.rim, glow * 0.6));
      halo.addColorStop(0.45, rgba(pal.body, glow * 0.22));
      halo.addColorStop(1, rgba(pal.body, 0));
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(c, c, haloR, 0, TAU);
      ctx.fill();

      // rings (shape language per state)
      const lw = Math.max(1, dpr * 1.2);
      ctx.lineCap = 'round';
      const ring = (rad: number, a: number, width = lw) => {
        ctx.strokeStyle = rgba(pal.rim, a);
        ctx.lineWidth = width;
        ctx.beginPath();
        ctx.arc(c, c, rad, 0, TAU);
        ctx.stroke();
      };
      switch (p.ring) {
        case 'concentric':
          ring(r * 1.3, 0.16 + 0.06 * breathe);
          ring(r * 1.55, 0.08 + 0.04 * breathe);
          break;
        case 'pulse': {
          ring(r * 1.22, 0.22);
          const ph = frozen ? 0.4 : (t * 0.55) % 1;
          ring(r * (1.12 + 0.55 * ph), 0.45 * (1 - ph), lw * 1.2);
          // permission arc at the top of the ring
          const a0 = -Math.PI / 2 - 0.6;
          ctx.strokeStyle = rgba(pal.core, 0.55);
          ctx.lineWidth = lw * 2;
          ctx.beginPath();
          ctx.arc(c, c, r * 1.22, a0, a0 + 1.2);
          ctx.stroke();
          break;
        }
        case 'waveform': {
          const amp = reactive ? r * (0.015 + 0.11 * lvl) : r * (0.02 + 0.012 * breathe);
          const rr = r * 1.2;
          ctx.strokeStyle = rgba(pal.rim, 0.55 + (reactive ? 0.35 * lvl : 0));
          ctx.lineWidth = lw * 1.3;
          ctx.beginPath();
          const n = 120;
          for (let i = 0; i <= n; i++) {
            const a = (i / n) * TAU;
            const wv = Math.sin(a * 6 + t * 3.1) * 0.55 + Math.sin(a * 11 - t * 4.3) * 0.3 + Math.sin(a * 3 + t * 1.7) * 0.15;
            const rad = rr + amp * wv;
            const x = c + Math.cos(a) * rad, y = c + Math.sin(a) * rad;
            if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          }
          ctx.closePath();
          ctx.stroke();
          ring(r * 1.45, 0.1);
          // a few controlled particles drifting outward; distance scales with level
          const count = 10;
          for (let i = 0; i < count; i++) {
            const a = i * 2.399963 + t * p.spinSpeed * (i % 2 ? 1 : -0.7);
            const ph = (t * 0.25 + i / count) % 1;
            const dist = r * (1.28 + ph * (0.3 + (reactive ? lvl * 0.35 : 0.08)));
            const pa = (1 - ph) * (0.35 + (reactive ? lvl * 0.5 : 0.1));
            ctx.fillStyle = rgba(pal.core, pa);
            ctx.beginPath();
            ctx.arc(c + Math.cos(a) * dist, c + Math.sin(a) * dist, Math.max(1, dpr * (1 + (i % 3) * 0.5)), 0, TAU);
            ctx.fill();
          }
          break;
        }
        case 'still':
          ring(r * 1.25, 0.14);
          break;
        case 'orbit': {
          ring(r * 1.24, 0.1);
          for (let k = 0; k < 2; k++) {
            const head = t * p.spinSpeed * (k ? -0.6 : 1) + k * Math.PI;
            const len = k ? 0.8 : 1.4;
            const rad = r * (k ? 1.36 : 1.24);
            const steps = 14;
            for (let s = 0; s < steps; s++) {
              const a1 = head - (s / steps) * len;
              const a2 = head - ((s + 1) / steps) * len;
              ctx.strokeStyle = rgba(s === 0 ? pal.core : pal.rim, (1 - s / steps) * (k ? 0.45 : 0.85));
              ctx.lineWidth = lw * (k ? 1.4 : 2.4) * (1 - (s / steps) * 0.6);
              ctx.beginPath();
              ctx.arc(c, c, rad, a2, a1);
              ctx.stroke();
            }
          }
          break;
        }
        case 'voice': {
          // speaking: three arcs on each side, pulsing outward like sound waves
          for (let k = 0; k < 3; k++) {
            const ph = frozen ? 0.25 + k * 0.25 : (t * 1.4 + k / 3) % 1;
            const rad = r * (1.18 + 0.45 * ph);
            ctx.strokeStyle = rgba(pal.rim, 0.7 * (1 - ph));
            ctx.lineWidth = lw * 2;
            for (const side of [0, Math.PI]) {
              ctx.beginPath();
              ctx.arc(c, c, rad, side - 0.55, side + 0.55);
              ctx.stroke();
            }
          }
          break;
        }
        case 'ripple': {
          for (let k = 0; k < 2; k++) {
            const ph = frozen ? 0.3 + k * 0.35 : (t / 1.6 + k * 0.5) % 1;
            const e = 1 - Math.pow(1 - ph, 3); // ease out: settles as it travels
            ring(r * (1.05 + 0.7 * e), 0.5 * (1 - ph), lw * (1.8 - ph));
          }
          break;
        }
        case 'pending': {
          ring(r * 1.22, 0.6 + 0.08 * breathe, lw * 2.4);
          ctx.save();
          ctx.setLineDash([lw * 4, lw * 5]);
          ctx.lineDashOffset = -t * p.spinSpeed * r;
          ring(r * 1.42, 0.35, lw);
          ctx.restore();
          break;
        }
        case 'burst': {
          if (age < 1.2) {
            const ph = age / 1.2;
            const e = 1 - Math.pow(1 - ph, 2);
            ring(r * (1.05 + 0.85 * e), 0.7 * (1 - ph), lw * 3 * (1 - ph) + lw);
          }
          ring(r * 1.22, 0.5, lw * 1.8);
          break;
        }
        case 'calm':
          ring(r * 1.2, 0.32, lw * 1.2);
          ring(r * 1.36, 0.12);
          break;
        case 'broken':
        case 'warning': {
          const segs = 6;
          const gap = p.ring === 'broken' ? 0.35 : 0.18;
          ctx.strokeStyle = rgba(pal.rim, 0.55 * flick);
          ctx.lineWidth = lw * 1.8;
          for (let s = 0; s < segs; s++) {
            const a = (s / segs) * TAU - Math.PI / 2 + gap / 2;
            ctx.beginPath();
            ctx.arc(c, c, r * 1.24, a, a + TAU / segs - gap);
            ctx.stroke();
          }
          break;
        }
      }

      // sphere body
      ctx.save();
      ctx.beginPath();
      ctx.arc(c, c, r, 0, TAU);
      ctx.clip();
      const body = ctx.createRadialGradient(c - r * 0.32, c - r * 0.38, r * 0.05, c + r * 0.1, c + r * 0.12, r * 1.15);
      body.addColorStop(0, rgba(mixRGB(pal.core, WHITE, 0.2), 1));
      body.addColorStop(0.35, rgba(pal.body, 0.98));
      body.addColorStop(0.8, rgba(mixRGB(pal.body, pal.shadow, 0.6), 1));
      body.addColorStop(1, rgba(pal.shadow, 1));
      ctx.fillStyle = body;
      ctx.fillRect(c - r, c - r, r * 2, r * 2);

      // internal flowing energy: three drifting blobs
      ctx.globalCompositeOperation = 'lighter';
      const fs = p.flowSpeed;
      for (let k = 0; k < 3; k++) {
        const a = t * fs * (k === 1 ? -1.3 : 1) + k * 2.1;
        const d = r * (0.32 + 0.08 * Math.sin(t * fs * 0.7 + k));
        const bx = c + Math.cos(a) * d, by = c + Math.sin(a) * d * 0.8;
        const br = r * (0.55 + 0.1 * k + (reactive ? lvl * 0.25 : 0));
        const g = ctx.createRadialGradient(bx, by, 0, bx, by, br);
        const col = k === 0 ? pal.core : k === 1 ? pal.rim : mixRGB(pal.body, WHITE, 0.3);
        const intensity = (st === 'processing' ? 0.34 : st === 'paused' ? 0.08 : 0.2) * flick;
        g.addColorStop(0, rgba(col, intensity));
        g.addColorStop(1, rgba(col, 0));
        ctx.fillStyle = g;
        ctx.fillRect(c - r, c - r, r * 2, r * 2);
      }
      ctx.globalCompositeOperation = 'source-over';

      // inner shadow towards the lower right, rim light along the edge
      const shade = ctx.createRadialGradient(c - r * 0.25, c - r * 0.3, r * 0.5, c, c, r * 1.05);
      shade.addColorStop(0, 'rgba(0,0,0,0)');
      shade.addColorStop(1, rgba(pal.shadow, 0.55));
      ctx.fillStyle = shade;
      ctx.fillRect(c - r, c - r, r * 2, r * 2);
      const rim = ctx.createRadialGradient(c, c, r * 0.82, c, c, r);
      rim.addColorStop(0, rgba(pal.rim, 0));
      rim.addColorStop(1, rgba(pal.rim, 0.45 * flick));
      ctx.fillStyle = rim;
      ctx.fillRect(c - r, c - r, r * 2, r * 2);
      // specular highlight
      const spec = ctx.createRadialGradient(c - r * 0.38, c - r * 0.45, 0, c - r * 0.38, c - r * 0.45, r * 0.42);
      spec.addColorStop(0, `rgba(255,255,255,${st === 'paused' ? 0.18 : 0.42})`);
      spec.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.fillStyle = spec;
      ctx.fillRect(c - r, c - r, r * 2, r * 2);
      ctx.restore();

      ctx.strokeStyle = rgba(pal.rim, 0.4 * flick);
      ctx.lineWidth = lw;
      ctx.beginPath();
      ctx.arc(c, c, r, 0, TAU);
      ctx.stroke();
      // glass reflection: a thin light arc just inside the upper-left rim
      ctx.strokeStyle = `rgba(255,255,255,${(st === 'paused' ? 0.1 : 0.24) * flick})`;
      ctx.lineWidth = lw * 1.3;
      ctx.beginPath();
      ctx.arc(c, c, r * 0.9, Math.PI * 1.08, Math.PI * 1.42);
      ctx.stroke();

      const glyphAlpha = st === 'approved' && age < 0.4 ? age / 0.4 : st === 'applied' ? 0.7 : 0.92;
      drawGlyph(ctx, p.glyph, c, r, glyphAlpha, mixRGB(pal.core, WHITE, 0.6));
      lastDraw = now;
    };

    const shouldLoop = () => visible && onScreen && !isMotionless(live.current.state, reduced);

    const frame = (now: number) => {
      raf = 0;
      if (!shouldLoop()) { running = false; return; }
      const st = live.current.state;
      let fps = stateParams(st).targetFps;
      if (st === 'approved' && now - stateSince > 1500) fps = 20; // burst done: steady
      if (now - lastDraw >= frameInterval(fps) - 2) draw(now, false);
      raf = requestAnimationFrame(frame);
    };

    const stopReducedPoll = () => { if (reducedPoll) { window.clearInterval(reducedPoll); reducedPoll = 0; } };

    const kick = () => {
      if (!visible || !onScreen) {
        if (raf) cancelAnimationFrame(raf);
        raf = 0; running = false; stopReducedPoll();
        return;
      }
      const st = live.current.state;
      if (reduced) {
        // static frame per state; while listening, redraw only on coarse level threshold crossings (at most 4/s)
        draw(performance.now(), true);
        lastBucket = levelBucket(lvl);
        stopReducedPoll();
        if (stateParams(st).audioReactive) {
          reducedPoll = window.setInterval(() => {
            const b = levelBucket(readLevel().value);
            if (b !== lastBucket) { lastBucket = b; draw(performance.now(), true); }
          }, 250);
        }
        return;
      }
      if (shouldLoop()) {
        if (!running) { running = true; lastT = performance.now(); lastDraw = 0; raf = requestAnimationFrame(frame); }
      } else {
        if (raf) cancelAnimationFrame(raf);
        raf = 0; running = false;
        draw(performance.now(), true); // motionless state: one static frame, no loop
      }
    };
    kickRef.current = kick;

    const onVis = () => { visible = !document.hidden; kick(); };
    document.addEventListener('visibilitychange', onVis);
    let io: IntersectionObserver | null = null;
    if (typeof IntersectionObserver !== 'undefined') {
      io = new IntersectionObserver((entries) => {
        const e = entries[entries.length - 1];
        if (e) { onScreen = e.isIntersecting; kick(); }
      });
      io.observe(canvas);
    }
    draw(performance.now(), true); // never blank, even before the first animation frame
    kick();

    return () => {
      kickRef.current = () => {};
      if (raf) cancelAnimationFrame(raf);
      raf = 0; running = false;
      stopReducedPoll();
      document.removeEventListener('visibilitychange', onVis);
      io?.disconnect();
    };
  }, [size, reduced]);

  // state change: restart the loop when leaving a motionless state, or redraw the static frame
  useEffect(() => { kickRef.current(); }, [state]);

  const canvasEl = (
    <canvas
      ref={ref}
      role="img"
      aria-label={ORB_LABEL[state]}
      data-orb-state={state}
      data-orb-reduced={reduced ? 'true' : 'false'}
      className={showStatus ? undefined : className}
      style={{ width: size, maxWidth: '100%', height: 'auto', aspectRatio: '1 / 1' }}
    />
  );
  if (!showStatus) return canvasEl;
  return (
    <div className={`flex flex-col items-center gap-2 ${className}`}>
      {canvasEl}
      <p role="status" data-testid="orb-status" className="text-center text-sm text-fog-300">
        {statusText ?? ORB_STATUS_TEXT[state]}
      </p>
    </div>
  );
}
