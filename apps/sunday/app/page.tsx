import Link from 'next/link';
import { Orb } from '@/components/Orb';
import { PROMISE, TAGLINE } from '@/lib/brand';

const STEPS = [
  { n: '1', title: 'Speak', text: 'The counter conversation in Telugu, Hindi or English, mixed the way people really talk.' },
  { n: '2', title: 'Understand', text: 'Kaira finds the product, quantity and agreed price, including corrections like “3 kaadu, 4 kilo”.' },
  { n: '3', title: 'Approve', text: 'You see the proposed sale with the exact words behind it, and confirm, edit or reject it.' },
  { n: '4', title: 'Trust the books', text: 'Only then do stock and revenue change, once, with an audit trail. Ask Kaira anything about it.' },
];

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-4xl flex-col items-center justify-center px-4 py-12 text-center">
      <Orb state="idle" size={150} />
      <h1 className="mt-6 text-3xl font-semibold tracking-wide text-fog-100 sm:text-4xl">Kaira</h1>
      <p className="mt-1 text-sm tracking-[0.2em] text-fog-500">{TAGLINE.toUpperCase()}</p>
      <p className="mt-5 max-w-xl text-lg text-fog-300">{PROMISE}</p>
      <p className="mt-2 max-w-xl text-sm text-fog-500">For kirana stores: voice in, verified ledger out. AI proposes, you decide, the database computes.</p>
      <ol className="mt-10 grid w-full gap-3 text-left sm:grid-cols-4">
        {STEPS.map((s) => (
          <li key={s.n} className="rounded-xl border border-ink-700 bg-ink-850 p-4">
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-glow/20 text-xs text-glow-soft">{s.n}</span>
            <p className="mt-2 text-sm font-medium text-fog-100">{s.title}</p>
            <p className="mt-1 text-xs leading-relaxed text-fog-500">{s.text}</p>
          </li>
        ))}
      </ol>
      <Link href="/login" className="mt-10 inline-flex min-h-[48px] items-center rounded-xl bg-glow px-8 text-base font-medium text-ink-950 hover:bg-glow-soft">Sign in to the demo shop</Link>
      <p className="mt-3 text-xs text-fog-600">Demo workspace with synthetic data only.</p>
    </main>
  );
}
