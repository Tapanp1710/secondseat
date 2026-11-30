// Smooth screen capture of the REAL running app for the Kaira videos.
//
// Why not Playwright's recordVideo: it (and the raw CDP screencast) delivers ~20 frames per second at 1080p, which looks
// choppy. So the page runs in SLOW MOTION while it is captured — CSS / Web Animations through the DevTools playback
// rate, and page JavaScript time (performance.now, requestAnimationFrame, setTimeout/setInterval) through an init script —
// and every scripted pause and keystroke is stretched by the same factor. ~20 captured frames per real second of
// half-speed content become ~40 per output second, assembled into a constant 30 fps video at normal speed.
// Nothing is generated: every frame is a frame Chrome rendered of the running app.
//
// Also: a visible cursor that glides (eased) to what is clicked, a soft click ring, and eased scrolling, so a viewer can
// follow what is being done. The cursor is an overlay drawn by this kit (pointer-events: none), not part of the app.
import { chromium } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';

export const SLOW = 2; // real seconds per output second

const INIT = (F) => {
  // ---- slow-motion page time ----
  const pn = performance.now.bind(performance);
  const t0 = pn();
  const vnow = () => t0 + (pn() - t0) / F;
  performance.now = vnow;
  const raf = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = (cb) => raf(() => cb(vnow()));
  const st = window.setTimeout.bind(window), si = window.setInterval.bind(window);
  window.setTimeout = (fn, ms = 0, ...a) => st(fn, (Number(ms) || 0) * F, ...a);
  window.setInterval = (fn, ms = 0, ...a) => si(fn, (Number(ms) || 0) * F, ...a);
  // ---- cursor overlay ----
  const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  let pos;
  try { pos = JSON.parse(sessionStorage.getItem('__kc') || 'null'); } catch { pos = null; }
  pos = pos || { x: innerWidth * 0.62, y: innerHeight * 0.7 };
  const mount = () => {
    if (document.getElementById('__kc')) return;
    const c = document.createElement('div');
    c.id = '__kc';
    c.style.cssText = 'position:fixed;left:0;top:0;width:26px;height:26px;z-index:2147483647;pointer-events:none;will-change:transform;filter:drop-shadow(0 2px 6px rgba(0,0,0,.45))';
    c.innerHTML = '<svg width="26" height="26" viewBox="0 0 26 26"><path d="M5 3l15 9.2-6.6 1.4L10 20z" fill="#f4f6fb" stroke="#0b0e14" stroke-width="1.3" stroke-linejoin="round"/></svg>';
    const ring = document.createElement('div');
    ring.id = '__kr';
    ring.style.cssText = 'position:fixed;left:0;top:0;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;border:2px solid rgba(130,167,255,.9);z-index:2147483646;pointer-events:none;opacity:0';
    document.documentElement.append(ring, c);
    c.style.transform = `translate(${pos.x - 5}px, ${pos.y - 3}px)`;
  };
  const save = () => { try { sessionStorage.setItem('__kc', JSON.stringify(pos)); } catch { /* */ } };
  window.__kc = {
    move(x, y, ms) {
      mount();
      const c = document.getElementById('__kc'), from = { ...pos }, s = vnow();
      return new Promise((res) => {
        const step = (now) => {
          const t = Math.min(1, (now - s) / ms), k = ease(t);
          pos = { x: from.x + (x - from.x) * k, y: from.y + (y - from.y) * k };
          c.style.transform = `translate(${pos.x - 5}px, ${pos.y - 3}px)`;
          if (t < 1) requestAnimationFrame(step); else { save(); res(); }
        };
        requestAnimationFrame(step);
      });
    },
    ring() {
      mount();
      const r = document.getElementById('__kr');
      r.style.left = pos.x + 'px'; r.style.top = pos.y + 'px';
      r.animate([{ transform: 'scale(.4)', opacity: 0.95 }, { transform: 'scale(1.5)', opacity: 0 }], { duration: 520, easing: 'cubic-bezier(.2,.7,.2,1)' });
    },
    where: () => pos,
    scrollBy(dy, ms) {
      const el = document.scrollingElement, from = el.scrollTop, s = vnow();
      const to = Math.max(0, Math.min(el.scrollHeight - innerHeight, from + dy));
      return new Promise((res) => {
        const step = (now) => {
          const t = Math.min(1, (now - s) / ms);
          el.scrollTop = from + (to - from) * ease(t);
          if (t < 1) requestAnimationFrame(step); else res();
        };
        requestAnimationFrame(step);
      });
    },
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();
};

export async function startCapture({ out, base, width = 1920, height = 1080 }) {
  const frames = join(out, 'frames');
  mkdirSync(frames, { recursive: true });
  const browser = await chromium.launch({ args: ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist', '--hide-scrollbars'] });
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
  await ctx.addInitScript(INIT, SLOW);
  const p = await ctx.newPage();
  p.setDefaultTimeout(60000 * SLOW);
  const cdp = await ctx.newCDPSession(p);
  await cdp.send('Animation.enable');
  const rate = () => cdp.send('Animation.setPlaybackRate', { playbackRate: 1 / SLOW }).catch(() => {});
  await rate();
  p.on('framenavigated', (f) => { if (f === p.mainFrame()) void rate(); });

  const index = [];
  const writes = [];
  let n = 0;
  cdp.on('Page.screencastFrame', (f) => {
    const name = `f${String(++n).padStart(6, '0')}.jpg`;
    index.push([name, f.metadata.timestamp]);
    writes.push(writeFile(join(frames, name), Buffer.from(f.data, 'base64')));
    cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {});
  });
  await p.goto(base + '/');
  await p.waitForTimeout(800);
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: width, maxHeight: height, everyNthFrame: 1 });
  const t0 = Date.now() / 1000;
  const timeline = [];

  const wait = (ms) => p.waitForTimeout(ms * SLOW);
  /** output-time seconds since capture start */
  const now = () => (Date.now() / 1000 - t0) / SLOW;
  async function glideTo(x, y, ms) {
    const from = await p.evaluate(() => window.__kc?.where() ?? { x: 0, y: 0 });
    const d = Math.hypot(x - from.x, y - from.y);
    const dur = ms ?? Math.min(900, Math.max(320, d * 0.75));
    await p.evaluate(([a, b, c]) => window.__kc.move(a, b, c), [x, y, dur]);
    await p.mouse.move(x, y);
  }
  /** bring a locator into view smoothly (eased), then glide the cursor to it */
  async function reveal(loc, { margin = 140 } = {}) {
    await loc.waitFor({ state: 'visible' });
    const b = await loc.boundingBox();
    const vh = height;
    if (b && (b.y < margin || b.y + b.height > vh - margin)) {
      const target = b.y + b.height / 2 - vh * 0.45;
      await p.evaluate(([dy, ms]) => window.__kc.scrollBy(dy, ms), [target, Math.min(1100, Math.max(450, Math.abs(target) * 0.9))]);
    }
    return loc.boundingBox();
  }
  async function point(loc) {
    const b = await reveal(loc);
    await glideTo(b.x + Math.min(b.width * 0.5, 60), b.y + b.height / 2);
    return b;
  }
  async function click(loc, { pause = 180 } = {}) {
    await point(loc);
    await wait(pause);
    await p.evaluate(() => window.__kc.ring());
    await loc.click({ timeout: 30000 * SLOW });
    await wait(260);
  }
  async function type(loc, text, { delay = 38 } = {}) {
    await click(loc);
    await loc.pressSequentially(text, { delay: delay * SLOW });
  }
  async function scroll(dy, ms = Math.min(1600, Math.max(600, Math.abs(dy) * 1.1))) {
    await p.evaluate(([a, b]) => window.__kc.scrollBy(a, b), [dy, ms]);
  }
  async function scene(id, title, seconds, body) {
    const s = now();
    const entry = { id, title, start_s: +s.toFixed(3), target_s: seconds };
    timeline.push(entry);
    try { await body(); } catch (e) { entry.error = String(e).slice(0, 300); console.error(`scene ${id} failed:`, e); }
    const left = seconds - (now() - s);
    if (left > 0) await wait(left * 1000);
    entry.end_s = +now().toFixed(3);
  }
  async function finish(meta = {}) {
    await wait(400);
    await cdp.send('Page.stopScreencast').catch(() => {});
    await Promise.all(writes);
    await browser.close();
    // ffconcat: each frame shown until the next one, in OUTPUT time (real time / SLOW)
    const lines = ['ffconcat version 1.0'];
    for (let i = 0; i < index.length; i++) {
      const [name, ts] = index[i];
      const next = i + 1 < index.length ? index[i + 1][1] : ts + 0.5 * SLOW;
      if (ts < t0) continue;
      lines.push(`file 'frames/${name}'`, `duration ${((next - Math.max(ts, t0)) / SLOW).toFixed(5)}`);
    }
    lines.push(`file 'frames/${index[index.length - 1][0]}'`);
    writeFileSync(join(out, 'frames.ffconcat'), lines.join('\n') + '\n');
    const total = (index.length ? (index[index.length - 1][1] - t0) / SLOW : 0) + 0.5;
    writeFileSync(join(out, 'timeline.json'), JSON.stringify({ ...meta, slow: SLOW, frames: index.length, total_s: +total.toFixed(2), scenes: timeline }, null, 2));
    return { frames: index.length, total_s: total, scenes: timeline };
  }
  return { p, wait, glideTo, reveal, point, click, type, scroll, scene, finish, now };
}
