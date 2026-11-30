'use client';
import { use, useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { LogOut } from 'lucide-react';
import { useRequireAuth } from '@/components/AuthProvider';
import { BizContext, NAV } from '@/components/BizContext';
import { NotificationBell } from '@/components/NotificationBell';
import { Orb } from '@/components/Orb';
import { OrbDock } from '@/components/OrbDock';
import { rememberOrb } from '@/lib/orbTransit';
import { useShopOrbState } from '@/lib/useShopOrbState';
import { ErrorBox, SkeletonList, useAsync } from '@/components/ui';
import { api, ApiError } from '@/lib/api';

export default function BizLayout({ children, params }: { children: React.ReactNode; params: Promise<{ biz: string }> }) {
  const { biz } = use(params);
  const { user, loading, signOut } = useRequireAuth();
  const pathname = usePathname();
  const list = useAsync(() => api.businesses(), [user?.id]);
  const shopOrb = useShopOrbState(biz);
  // one notification bell, mounted where it is visible (it polls; never mount a hidden second copy)
  const [desktop, setDesktop] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia('(min-width: 768px)');
    const on = () => setDesktop(mq.matches);
    on(); mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);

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
  // the dock shows the live orb everywhere except where a large orb is already on screen (its own page, the counter, Ask)
  const dockLive = !/\/(kaira|counter|ask)(\/|$)/.test(pathname);
  // the orb travels: on any link click, record where it is so the destination can animate from there
  const onNavigate = (e: React.MouseEvent) => {
    const a = (e.target as Element).closest('a');
    if (!a) return;
    const hero = document.querySelector('[data-orb-hero]');
    if (hero) rememberOrb(hero, 'dock');
    else if (a.getAttribute('href')?.endsWith('/kaira')) rememberOrb(document.querySelector('[data-orb-dock-box]'), 'page');
  };
  const demo = business.demo_data !== false;

  return (
    <BizContext.Provider value={{ id: biz, business, isOwner: business.role === 'owner', shopOrb }}>
      <div className="min-h-screen md:flex" onClickCapture={onNavigate}>
        <aside className="k-nav sticky top-0 z-30 border-b border-white/[0.06] md:h-screen md:w-[248px] md:shrink-0 md:border-b-0 md:border-r">
          <div className="flex h-full flex-col">
            {/* brand + business */}
            <div className="flex items-center justify-between gap-3 px-4 pb-2 pt-3 md:block md:px-5 md:pb-5 md:pt-6">
              <div className="flex min-w-0 items-center gap-3 md:block">
                <OrbDock biz={biz} state={shopOrb.state} live={dockLive} />
                <div className="min-w-0 md:mt-6">
                  <p className="hidden items-center justify-between text-2xs font-medium uppercase tracking-[0.08em] text-fog-600 md:flex">
                    Business
                    <Link href="/select" aria-label="Switch business" className="normal-case tracking-normal text-fog-500 hover:text-glow">Switch</Link>
                  </p>
                  <Link href="/select" title="Switch business" className="block truncate text-sm font-medium text-fog-100 hover:text-glow-soft md:mt-1 md:text-[15px]">{business.name}</Link>
                  {demo && <p className="hidden text-xs text-amberx/90 md:mt-0.5 md:block">Synthetic demo data</p>}
                </div>
              </div>
              <div className="flex items-center gap-1 md:hidden">
                {!desktop && <NotificationBell biz={biz} />}
                <button onClick={() => void signOut()} aria-label="Sign out" className="k-trans rounded-k-sm p-2 text-fog-300 hover:bg-white/[0.06] hover:text-fog-100">
                  <LogOut size={16} aria-hidden />
                </button>
              </div>
            </div>

            <nav aria-label="Workspace" className="flex gap-1 overflow-x-auto px-3 pb-2.5 [scrollbar-width:none] md:block md:flex-1 md:space-y-0.5 md:overflow-y-auto md:px-3 md:pb-4">
              {nav.map((n) => {
                const href = `/b/${biz}/${n.slug}`;
                const active = pathname === href || pathname.startsWith(href + '/');
                return (
                  <Link key={n.slug} href={href} aria-current={active ? 'page' : undefined}
                    className={`k-trans relative shrink-0 rounded-k-sm px-3 py-2 text-sm md:block md:py-[7px] ${active
                      ? 'bg-white/[0.07] font-medium text-fog-100 md:before:absolute md:before:left-0 md:before:top-1/2 md:before:h-4 md:before:w-[3px] md:before:-translate-y-1/2 md:before:rounded-full md:before:bg-glow'
                      : 'text-fog-500 hover:bg-white/[0.035] hover:text-fog-200'}`}>
                    {n.label}
                  </Link>
                );
              })}
            </nav>

            {/* account (desktop) */}
            <div className="hidden border-t border-white/[0.06] px-4 py-4 md:block">
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate text-xs text-fog-200" title={user.email}>{user.display_name ?? user.email}</p>
                  <p className="text-2xs capitalize text-fog-600">{business.role}</p>
                </div>
                {desktop && <NotificationBell biz={biz} placement="up" />}
              </div>
              <button onClick={() => void signOut()} className="k-trans mt-3 inline-flex items-center gap-1.5 rounded-k-sm px-2 py-1.5 text-xs text-fog-500 hover:bg-white/[0.05] hover:text-fog-100">
                <LogOut size={13} aria-hidden /> Sign out
              </button>
            </div>
          </div>
        </aside>

        <main className="min-w-0 flex-1 px-4 pb-16 pt-6 sm:px-6 md:px-10 md:pt-9">
          <div className="mx-auto max-w-[1120px]">
            {demo && (
              <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-amberx/25 bg-amberx/[0.06] px-3 py-1 text-2xs font-medium tracking-[0.1em] text-amberx/90" data-testid="demo-banner">
                <span className="h-1.5 w-1.5 rounded-full bg-amberx/80" aria-hidden />
                DEMO WORKSPACE · SYNTHETIC DATA
              </p>
            )}
            <div className="k-enter">{children}</div>
          </div>
        </main>
      </div>
    </BizContext.Provider>
  );
}
