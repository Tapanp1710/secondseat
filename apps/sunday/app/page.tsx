import Link from 'next/link';
import { Orb } from '@/components/Orb';
import { KairaMark } from '@/components/KairaMark';
import { PROMISE, TAGLINE } from '@/lib/brand';

const STEPS = [
  { n: '01', title: 'Speak', text: 'The counter conversation in Telugu, Hindi or English, mixed the way people really talk.' },
  { n: '02', title: 'Understand', text: 'Kaira finds the product, quantity and agreed price, including corrections like “3 kaadu, 4 kilo”.' },
  { n: '03', title: 'Approve', text: 'You see the proposed sale with the exact words behind it, and confirm, edit or reject it.' },
  { n: '04', title: 'Trust the books', text: 'Only then do stock and revenue change, once, with an audit trail. Ask Kaira anything about it.' },
];

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-[1120px] flex-col px-5 py-6 sm:px-8">
      <header className="flex items-center gap-2.5 text-fog-200">
        <KairaMark />
        <span className="text-[13px] font-semibold tracking-[0.28em]">KAIRA</span>
      </header>

      <section className="grid flex-1 items-center gap-10 py-10 lg:grid-cols-[1.05fr_0.95fr] lg:gap-16">
        <div className="k-enter">
          <p className="k-label">{TAGLINE}</p>
          <h1 className="mt-3 text-5xl font-semibold tracking-[-0.03em] text-fog-100 sm:text-6xl">Kaira</h1>
          <p className="mt-5 max-w-xl text-xl leading-snug text-fog-200 sm:text-2xl">{PROMISE}</p>
          <p className="mt-4 max-w-lg text-[15px] leading-relaxed text-fog-500">
            For kirana stores: voice in, verified ledger out. AI proposes, you decide, the database computes.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link href="/login" className="k-trans inline-flex min-h-[48px] items-center rounded-k bg-glow px-7 text-[15px] font-medium text-ink-950 shadow-[inset_0_1px_0_rgba(255,255,255,0.35),0_10px_28px_-10px_rgba(130,167,255,0.75)] hover:bg-glow-soft">
              Sign in to the demo shop
            </Link>
            <span className="text-xs text-fog-600">Demo workspace with synthetic data only.</span>
          </div>
        </div>

        <div className="k-float relative mx-auto flex w-full max-w-md flex-col items-center px-6 py-10">
          <Orb state="idle" size={190} />
          <p className="mt-4 text-sm text-fog-300">Ready. Not listening.</p>
          <p className="mt-1 text-xs text-fog-600">The microphone turns on only when you press Speak.</p>
        </div>
      </section>

      <ol className="grid gap-px overflow-hidden rounded-k border border-white/[0.07] bg-white/[0.07] sm:grid-cols-2 lg:grid-cols-4">
        {STEPS.map((s) => (
          <li key={s.n} className="bg-ink-900/80 p-5 backdrop-blur">
            <p className="k-num text-xs font-medium text-glow">{s.n}</p>
            <p className="mt-2 text-sm font-semibold text-fog-100">{s.title}</p>
            <p className="mt-1.5 text-[13px] leading-relaxed text-fog-500">{s.text}</p>
          </li>
        ))}
      </ol>
    </main>
  );
}
