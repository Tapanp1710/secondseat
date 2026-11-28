'use client';
import { use } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { LogOut } from 'lucide-react';
import { useRequireAuth } from '@/components/AuthProvider';
import { BizContext, NAV } from '@/components/BizContext';
import { NotificationBell } from '@/components/NotificationBell';
import { Orb } from '@/components/Orb';
import { Badge, ErrorBox, SkeletonList, useAsync } from '@/components/ui';
import { api, ApiError } from '@/lib/api';

export default function BizLayout({ children, params }: { children: React.ReactNode; params: Promise<{ biz: string }> }) {
  const { biz } = use(params);
  const { user, loading, signOut } = useRequireAuth();
  const pathname = usePathname();
  const list = useAsync(() => api.businesses(), [user?.id]);

  if (loading || !user) return <div className="flex min-h-screen items-center justify-center"><Orb state="processing" size={100} /></div>;
  if (list.loading) return <div className="mx-auto max-w-3xl p-6"><SkeletonList rows={3} /></div>;
  if (list.error) {
    const unauth = list.error instanceof ApiError && list.error.status === 401;
    return <div className="mx-auto max-w-xl p-6">{unauth ? null : <ErrorBox message={list.message} onRetry={() => void list.reload()} />}</div>;
  }
  const business = list.data?.items.find((b) => b.id === biz);
  if (!business) {
    return (
      <main className="flex min-h-screen flex-col items-center justify-center gap-3 px-4 text-center">
        <p className="text-fog-100">This business is not available.</p>
        <p className="text-sm text-fog-500">It does not exist, or your account is not a member of it.</p>
        <Link href="/select" className="text-sm text-glow-soft underline-offset-4 hover:underline">Choose a business</Link>
      </main>
    );
  }
  const nav = NAV[business.kind] ?? NAV.kirana;

  return (
    <BizContext.Provider value={{ id: biz, business, isOwner: business.role === 'owner' }}>
      <div className="min-h-screen md:flex">
        <aside className="border-b border-ink-700 bg-ink-950 md:sticky md:top-0 md:h-screen md:w-56 md:shrink-0 md:border-b-0 md:border-r">
          <div className="flex items-center justify-between gap-2 px-4 py-3 md:block md:py-5">
            <div>
              <Link href="/select" className="block text-xs tracking-[0.3em] text-fog-500 hover:text-fog-300">KAIRA</Link>
              <p className="mt-0.5 text-base text-fog-100">{business.name}</p>
              <div className="mt-1"><Badge tone="amber" title="All data in this prototype is synthetic">Demo data</Badge></div>
            </div>
            <div className="flex items-center gap-2 md:mt-6 md:block md:space-y-2">
              <p className="hidden truncate text-xs text-fog-500 md:block" title={user.email}>{user.display_name ?? user.email}<span className="ml-1 text-fog-600">({business.role})</span></p>
              <NotificationBell biz={biz} />
              <button onClick={() => void signOut()} className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs text-fog-300 hover:bg-ink-800 hover:text-fog-100">
                <LogOut size={14} aria-hidden /> Sign out
              </button>
            </div>
          </div>
          <nav aria-label="Workspace" className="flex gap-1 overflow-x-auto px-3 pb-2 md:block md:space-y-0.5 md:overflow-visible md:pb-0">
            {nav.map((n) => {
              const href = `/b/${biz}/${n.slug}`;
              const active = pathname === href || pathname.startsWith(href + '/');
              return (
                <Link key={n.slug} href={href} aria-current={active ? 'page' : undefined}
                  className={`shrink-0 rounded-lg px-3 py-2 text-sm transition-colors md:block ${active ? 'bg-ink-800 text-fog-100' : 'text-fog-500 hover:bg-ink-850 hover:text-fog-100'}`}>
                  {n.label}
                </Link>
              );
            })}
          </nav>
        </aside>
        <main className="min-w-0 flex-1 px-4 py-6 md:px-8">
          <div className="mx-auto max-w-5xl">
            {business.demo_data !== false && (
              <p className="mb-4 rounded-lg border border-amberx/40 bg-amberx/10 px-3 py-1.5 text-center text-[11px] font-medium tracking-wider text-amberx" data-testid="demo-banner">
                DEMO WORKSPACE · SYNTHETIC DATA
              </p>
            )}
            {children}
          </div>
        </main>
      </div>
    </BizContext.Provider>
  );
}
