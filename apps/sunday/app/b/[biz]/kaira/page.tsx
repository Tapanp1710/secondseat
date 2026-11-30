'use client';
import { useLayoutEffect, useRef } from 'react';
import Link from 'next/link';
import { ArrowRight, MessageSquareText, Mic } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Orb } from '@/components/Orb';
import { flipFrom, takeOrbOrigin } from '@/lib/orbTransit';
import { ORB_STATUS_TEXT } from '@/lib/orbState';

/** Kaira's own page: the orb, large, with its real status and the two ways to work with it. The microphone is never
 * started here; it turns on only from Speak on the counter. Leaving this page shrinks the orb into its dock in the
 * navigation; opening it from the dock grows it back (lib/orbTransit.ts). */
export default function KairaHome() {
  const { id, business, shopOrb: { state, pending } } = useBiz();
  const hero = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const from = takeOrbOrigin('page');
    if (from && hero.current) flipFrom(hero.current, from, 760);
  }, []);
  const tint = state === 'confirmation' ? 'text-amberx' : 'text-fog-200';

  return (
    <div className="flex min-h-[calc(100vh-11rem)] flex-col items-center justify-center py-6 text-center">
      <div ref={hero} data-orb-hero className="relative z-10">
        <div className="hidden sm:block"><Orb state={state} size={380} /></div>
        <div className="sm:hidden"><Orb state={state} size={250} /></div>
      </div>
      <p className={`mt-2 text-lg font-medium ${tint}`} role="status" data-testid="orb-status">{ORB_STATUS_TEXT[state]}</p>
      <p className="mt-1 max-w-md text-sm text-fog-500">
        {pending > 0
          ? <><Link href={`/b/${id}/decisions`} className="text-amberx underline-offset-4 hover:underline">{pending} decision{pending === 1 ? '' : 's'} waiting for you</Link> at {business.name}.</>
          : <>Kaira is ready for {business.name}. The microphone is off until you press Speak.</>}
      </p>

      <div className="mt-9 grid w-full max-w-xl gap-3 sm:grid-cols-2">
        <Link href={`/b/${id}/counter`} className="k-float k-trans group flex items-center gap-4 p-5 text-left hover:border-glow/40">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-glow text-ink-950"><Mic size={20} aria-hidden /></span>
          <span className="min-w-0 flex-1">
            <span className="block text-[15px] font-semibold text-fog-100">Talk at the counter</span>
            <span className="mt-0.5 block text-xs leading-relaxed text-fog-500">Speak or type the deal. Kaira proposes the sale; you approve it.</span>
          </span>
          <ArrowRight size={16} aria-hidden className="text-fog-600 transition-transform group-hover:translate-x-0.5 group-hover:text-glow" />
        </Link>
        <Link href={`/b/${id}/ask`} className="k-float k-trans group flex items-center gap-4 p-5 text-left hover:border-glow/40">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-white/15 bg-white/[0.06] text-fog-100"><MessageSquareText size={19} aria-hidden /></span>
          <span className="min-w-0 flex-1">
            <span className="block text-[15px] font-semibold text-fog-100">Ask Kaira</span>
            <span className="mt-0.5 block text-xs leading-relaxed text-fog-500">Sales, stock, what to reorder: answered from your own records.</span>
          </span>
          <ArrowRight size={16} aria-hidden className="text-fog-600 transition-transform group-hover:translate-x-0.5 group-hover:text-glow" />
        </Link>
      </div>
      <p className="mt-6 text-xs text-fog-600">Kaira never speaks. It listens only after consent and when you press Speak.</p>
    </div>
  );
}
