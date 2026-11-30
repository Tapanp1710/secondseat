'use client';
import { useLayoutEffect, useRef } from 'react';
import Link from 'next/link';
import { Orb } from '@/components/Orb';
import { KairaMark } from '@/components/KairaMark';
import { flipFrom, takeOrbOrigin } from '@/lib/orbTransit';
import { ORB_LABEL, type OrbState } from '@/lib/orbState';

/** The small orb docked in the navigation (where the brand mark sits). It links to the orb's own page. When the large
 * orb page was just left, the dock animates the orb shrinking into place (the shell records the large orb's position on
 * the click that leaves the page). On pages that show their own large orb (the orb page, the counter), the dock shows the
 * static mark instead, so there is never a second live orb. */
export function OrbDock({ biz, state, live }: { biz: string; state: OrbState; live: boolean }) {
  const box = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    if (!live || !box.current) return;
    const from = takeOrbOrigin('dock');
    if (from) flipFrom(box.current, from);
  }, [live]);
  return (
    <Link href={`/b/${biz}/kaira`} data-testid="orb-dock"
      className="flex items-center gap-2.5 text-[13px] font-semibold tracking-[0.28em] text-fog-200 hover:text-fog-100"
      title={live ? `${ORB_LABEL[state]}. Open Kaira` : 'Open Kaira'}>
      <span ref={box} data-orb-dock-box className="relative z-50 inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center" aria-hidden>
        {live ? <Orb state={state} size={34} /> : <KairaMark />}
      </span>KAIRA</Link>
  );
}
