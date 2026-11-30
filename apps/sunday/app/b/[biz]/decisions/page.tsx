'use client';
import { useBiz } from '@/components/BizContext';
import { DecisionCard, isActive } from '@/components/DecisionCard';
import { useState } from 'react';
import { Button, Empty, ErrorBox, PageTitle, SkeletonList, useAsync } from '@/components/ui';
import { api, type Decision } from '@/lib/api';

const HISTORY_STEP = 10;

function SectionHead({ title, count, tone, children }: { title: string; count: number; tone?: 'amber'; children?: React.ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-fog-200">
        {tone === 'amber' && count > 0 && <span className="h-1.5 w-1.5 rounded-full bg-amberx" aria-hidden />}
        {title} <span className={`k-num font-normal ${tone === 'amber' && count > 0 ? 'text-amberx' : 'text-fog-500'}`}>({count})</span>
      </h2>
      {children}
    </div>
  );
}

export default function Decisions() {
  const { id } = useBiz();
  const [reviewing, setReviewing] = useState(false);
  const [queue, setQueue] = useState<number[]>([]);
  const [idx, setIdx] = useState(0);
  const [done, setDone] = useState({ confirmed: 0, rejected: 0, kept: 0 });
  const d = useAsync(() => api.decisions(id, 'all'), [id]);
  const items = d.data?.items ?? [];
  const open = items.filter(isActive).sort((a, b) => (a.status === 'pending' ? 0 : 1) - (b.status === 'pending' ? 0 : 1));
  // most recently decided first, so what was just confirmed or rejected is at the top of the history
  const when = (x: Decision) => Date.parse(x.decided_at ?? x.created_at) || 0;
  const history = items.filter((x) => !isActive(x)).sort((a, b) => when(b) - when(a));
  const [histShown, setHistShown] = useState(HISTORY_STEP);

  function startReview() {
    setQueue(open.map((x) => x.id)); setIdx(0); setDone({ confirmed: 0, rejected: 0, kept: 0 }); setReviewing(true);
  }
  const current = reviewing ? items.find((x) => x.id === queue[idx]) : undefined;
  const finished = reviewing && idx >= queue.length;

  function changed(nd?: Decision) {
    if (reviewing && nd && current && nd.id === current.id && !(nd.status === 'pending' && nd.version !== current.version)) {
      // advance after an outcome; an edit (new version, still pending) stays so the new version can be confirmed
      setDone((c) => ({ confirmed: c.confirmed + (nd.status === 'confirmed' ? 1 : 0), rejected: c.rejected + (nd.status === 'rejected' ? 1 : 0), kept: c.kept + (nd.status === 'deferred' || nd.status === 'needs_clarification' ? 1 : 0) }));
      setIdx((i) => i + 1);
    }
    if (nd) d.setData((cur) => cur && { items: cur.items.map((x) => (x.id === nd.id ? nd : x)) });
    void d.reload(true);
  }

  return (
    <div className="space-y-8">
      <PageTitle title="Pending decisions" sub="Nothing is recorded until you approve it here" />
      {d.loading && <SkeletonList />}
      {d.error && <ErrorBox message={d.message} onRetry={() => void d.reload()} />}
      {d.data && (
        <>
          <section aria-label="Waiting for you">
            <SectionHead title="Waiting for you" count={open.length} tone="amber">
              {open.length > 0 && !reviewing && <Button variant="primary" onClick={startReview}>Review one by one</Button>}
              {reviewing && <Button variant="ghost" onClick={() => setReviewing(false)}>Back to list</Button>}
            </SectionHead>
            {reviewing ? (
              finished ? (
                <div className="k-panel p-8 text-center" role="status">
                  <p className="font-medium text-fog-100">Review finished</p>
                  <p className="mt-1 text-sm text-fog-300">{done.confirmed} recorded, {done.rejected} rejected, {done.kept} kept for later (inventory unchanged for those).</p>
                  <div className="mt-4 flex justify-center"><Button onClick={() => setReviewing(false)}>Back to list</Button></div>
                </div>
              ) : current ? (
                <div className="space-y-3">
                  <p className="k-num text-sm text-fog-300" role="status">Decision {idx + 1} of {queue.length}</p>
                  <div className="h-1 overflow-hidden rounded-full bg-white/[0.07]" aria-hidden><div className="h-full bg-glow transition-all" style={{ width: `${(idx / queue.length) * 100}%` }} /></div>
                  <DecisionCard key={`${current.id}-${current.version}`} d={current} biz={id} onChanged={changed} review />
                </div>
              ) : <p className="text-sm text-fog-500">This decision is no longer available.</p>
            ) : open.length === 0 ? <Empty title="No pending decisions" hint="When Kaira hears a deal at the counter, it proposes the sale here for you to approve." /> : (
              <div className="space-y-4">{open.map((x) => <DecisionCard key={x.id} d={x} biz={id} onChanged={changed} />)}</div>
            )}
          </section>
          <section aria-label="History">
            <SectionHead title="History" count={history.length}>
              {history.length > HISTORY_STEP && <span className="text-xs text-fog-500">Latest <span className="k-num">{Math.min(histShown, history.length)}</span> of <span className="k-num">{history.length}</span></span>}
            </SectionHead>
            {history.length === 0 ? <p className="k-inset px-4 py-6 text-center text-sm text-fog-500">Approved, rejected and stale decisions will be listed here.</p> : (
              <div className="k-panel k-rows overflow-hidden">
                {history.slice(0, histShown).map((x) => <DecisionCard key={x.id} d={x} biz={id} onChanged={changed} compact />)}
                {history.length > histShown && (
                  <div className="flex justify-center py-1.5"><Button variant="ghost" className="!min-h-[32px] text-xs" onClick={() => setHistShown((n) => n + HISTORY_STEP)}>Show more</Button></div>
                )}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
