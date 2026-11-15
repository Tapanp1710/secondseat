'use client';
import { useBiz } from '@/components/BizContext';
import { DecisionCard, isActive } from '@/components/DecisionCard';
import { Empty, ErrorBox, PageTitle, SkeletonList, useAsync } from '@/components/ui';
import { api, type Decision } from '@/lib/api';

export default function Decisions() {
  const { id } = useBiz();
  const d = useAsync(() => api.decisions(id, 'all'), [id]);
  const items = d.data?.items ?? [];
  const open = items.filter(isActive).sort((a, b) => (a.status === 'pending' ? 0 : 1) - (b.status === 'pending' ? 0 : 1));
  const history = items.filter((x) => !isActive(x));

  function changed(nd?: Decision) {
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
            <h2 className="mb-3 text-sm text-fog-300">Waiting for you ({open.length})</h2>
            {open.length === 0 ? <Empty title="No pending decisions" hint="When Sunday hears a deal at the counter, it proposes the sale here for you to approve." /> : (
              <div className="space-y-4">{open.map((x) => <DecisionCard key={x.id} d={x} biz={id} onChanged={changed} />)}</div>
            )}
          </section>
          <section aria-label="History">
            <h2 className="mb-3 text-sm text-fog-300">History ({history.length})</h2>
            {history.length === 0 ? <p className="text-sm text-fog-500">Approved, rejected and stale decisions will be listed here.</p> : (
              <div className="space-y-4">{history.map((x) => <DecisionCard key={x.id} d={x} biz={id} onChanged={changed} />)}</div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
