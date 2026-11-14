'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import {
  Activity, ArrowLeftRight, BellRing, BookOpen, Briefcase, Gavel, LayoutDashboard, LogOut, MessageSquare, Menu, Mic, ShieldCheck,
  SlidersHorizontal, Target, X,
} from 'lucide-react';
import { useAuth } from './AuthProvider';
import { Loading } from './ui';
import { formatDate } from '@/lib/format';

const NAV = [
  { href: '/', label: 'Overview', icon: LayoutDashboard },
  { href: '/business', label: 'Business', icon: Briefcase },
  { href: '/operations', label: 'Operations', icon: Activity },
  { href: '/alerts', label: 'Early warnings', icon: BellRing },
  { href: '/memory', label: 'Memory', icon: BookOpen },
  { href: '/decisions', label: 'Decision Room', icon: Gavel },
  { href: '/predictions', label: 'Predictions', icon: Target },
  { href: '/voice', label: 'Voice Console', icon: Mic },
  { href: '/assistant', label: 'Assistant', icon: MessageSquare },
  { href: '/scenarios', label: 'Scenarios', icon: SlidersHorizontal },
  { href: '/admin', label: 'Admin', icon: ShieldCheck, exec: true },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const { user, meta, loading, signOut, switchOrg } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  useEffect(() => { if (!loading && !user) router.replace('/login'); }, [loading, user, router]);
  useEffect(() => setOpen(false), [pathname]);

  if (loading || !user) {
    return <div className="mx-auto max-w-md p-8"><Loading label="Checking session…" /></div>;
  }

  const orgs = meta?.orgs ?? [];
  const currentOrg = meta?.org.key;
  const otherOrgs = orgs.filter((o) => o.key !== currentOrg);
  const items = NAV.filter((n) => !n.exec || user.role === 'executive');
  const active = (href: string) => (href === '/' ? pathname === '/' : pathname.startsWith(href));

  const nav = (
    <nav aria-label="Main" className="flex-1 space-y-0.5 px-2 py-3">
      {items.map(({ href, label, icon: Icon }) => (
        <Link
          key={href} href={href} aria-current={active(href) ? 'page' : undefined}
          className={`flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium ${active(href) ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'}`}
        >
          <Icon className="h-4 w-4" aria-hidden /> {label}
        </Link>
      ))}
    </nav>
  );

  return (
    <div className="min-h-screen lg:flex">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="px-5 py-4 text-base font-semibold tracking-tight">Second<span className="text-indigo-600">Seat</span></div>
        {nav}
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/40" onClick={() => setOpen(false)} aria-hidden />
          <div role="dialog" aria-modal="true" aria-label="Navigation" className="relative flex h-full w-64 flex-col bg-white shadow-xl">
            <div className="flex items-center justify-between px-5 py-4">
              <span className="text-base font-semibold">Second<span className="text-indigo-600">Seat</span></span>
              <button onClick={() => setOpen(false)} aria-label="Close navigation" className="rounded p-1 hover:bg-slate-100"><X className="h-5 w-5" /></button>
            </div>
            {nav}
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <div role="note" data-testid="demo-banner" className="bg-amber-100 px-4 py-1.5 text-center text-xs font-semibold tracking-wide text-amber-900">
          {meta?.org.banner ?? 'SIMULATED DEMO ORGANISATION — ALL BUSINESS DATA IS SYNTHETIC.'}
        </div>
        <header className="sticky top-0 z-30 flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-slate-200 bg-white/95 px-4 py-2.5 backdrop-blur">
          <button className="rounded p-1.5 hover:bg-slate-100 lg:hidden" onClick={() => setOpen(true)} aria-label="Open navigation"><Menu className="h-5 w-5" /></button>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold" data-testid="org-name">{meta?.org.name ?? 'SecondSeat'}</p>
            {meta?.sim_as_of && <p className="text-xs text-slate-500" data-testid="sim-as-of">Simulation as of {formatDate(meta.sim_as_of)}</p>}
          </div>
          {orgs.length > 1 && otherOrgs.length > 0 && (
            <div className="flex items-center gap-1.5" data-testid="org-switcher">
              <span className="sr-only">Current organisation: {meta?.org.name}</span>
              {otherOrgs.length === 1 ? (
                <button className="btn-secondary !px-2 !py-1 text-xs" onClick={() => void switchOrg(otherOrgs[0].key)}
                  title={`Sign out and sign in to ${otherOrgs[0].name}`} data-testid="switch-org">
                  <ArrowLeftRight className="h-3.5 w-3.5" aria-hidden /> Switch organisation
                </button>
              ) : (
                <>
                  <label htmlFor="switch-org" className="sr-only">Switch organisation</label>
                  <select id="switch-org" className="input !w-auto !py-1 text-xs" value="" data-testid="switch-org"
                    onChange={(e) => { if (e.target.value) void switchOrg(e.target.value); }}>
                    <option value="">Switch organisation…</option>
                    {otherOrgs.map((o) => <option key={o.key} value={o.key}>{o.name}</option>)}
                  </select>
                </>
              )}
            </div>
          )}
          <div className="ml-auto flex items-center gap-3">
            <div className="text-right text-xs leading-tight">
              <p className="font-medium text-slate-800" data-testid="user-name">{user.display_name}</p>
              <p className="text-slate-500" data-testid="user-role">{user.role}</p>
            </div>
            <button className="btn-secondary" onClick={signOut}><LogOut className="h-4 w-4" aria-hidden /> Sign out</button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-5 sm:px-6">{children}</main>
      </div>
    </div>
  );
}
