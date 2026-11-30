// The orb "travels" between its dedicated page (large) and its dock in the navigation (small). Each side records where
// the orb last was on screen; the side that appears next reads it and animates from there (a FLIP: position and scale
// only, GPU-cheap). Purely visual: no state, no audio. Skipped entirely under prefers-reduced-motion.

export type OrbRect = { x: number; y: number; w: number; h: number; at: number };
const KEY = 'kaira-orb-transit';
const FRESH_MS = 1500;

export function rememberOrb(el: Element | null, to: 'dock' | 'page'): void {
  if (!el || typeof sessionStorage === 'undefined') return;
  const r = el.getBoundingClientRect();
  if (!r.width) return;
  try { sessionStorage.setItem(KEY, JSON.stringify({ to, x: r.left, y: r.top, w: r.width, h: r.height, at: Date.now() })); } catch { /* storage off */ }
}

/** The rect the orb is arriving from, if it was just recorded for this destination; consumed once. */
export function takeOrbOrigin(to: 'dock' | 'page'): OrbRect | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    const v = JSON.parse(raw) as OrbRect & { to: string };
    if (v.to !== to) return null;
    sessionStorage.removeItem(KEY);
    return Date.now() - v.at < FRESH_MS ? v : null;
  } catch { return null; }
}

export function reducedMotion(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

/** Animate `el` from the rect `from` to where it is now (translate + scale), then clear the transform. */
export function flipFrom(el: HTMLElement, from: OrbRect, ms = 700): void {
  if (reducedMotion()) return;
  const to = el.getBoundingClientRect();
  if (!to.width) return;
  const s = from.w / to.width;
  const dx = from.x + from.w / 2 - (to.left + to.width / 2);
  const dy = from.y + from.h / 2 - (to.top + to.height / 2);
  el.style.transformOrigin = 'center center';
  const keyframes = [{ transform: `translate(${dx}px, ${dy}px) scale(${s})` }, { transform: 'none' }];
  // Web Animations: a transform-only animation runs on the compositor, so it keeps playing smoothly while the new page
  // renders (a CSS transition started from script was mostly over before the first frames were painted).
  if (typeof el.animate === 'function') {
    el.animate(keyframes, { duration: ms, easing: 'cubic-bezier(.2,.7,.2,1)', fill: 'backwards' });
    return;
  }
  el.style.transform = keyframes[0].transform;
  el.getBoundingClientRect();
  requestAnimationFrame(() => {
    el.style.transition = `transform ${ms}ms cubic-bezier(.2,.7,.2,1)`;
    el.style.transform = 'none';
    window.setTimeout(() => { el.style.transition = ''; el.style.transform = ''; }, ms + 80);
  });
}
