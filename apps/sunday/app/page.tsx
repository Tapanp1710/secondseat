import Link from 'next/link';
import { Orb } from '@/components/Orb';

export default function Home() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center px-4">
      <Orb state="idle" size={280} />
      <h1 className="mt-6 text-sm font-normal tracking-[0.3em] text-fog-300">Sunday</h1>
      <Link href="/login" className="mt-10 text-sm text-fog-500 underline-offset-4 transition-colors hover:text-fog-100 hover:underline">Sign in</Link>
    </main>
  );
}
