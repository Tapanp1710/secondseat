'use client';
import Link from 'next/link';
import { useState } from 'react';
import { MessagesSquare } from 'lucide-react';
import { api } from '@/lib/api';
import { useAsync, useDebounced } from '@/lib/hooks';
import { Async, Badge, Card, EvidenceChips, Select } from '@/components/ui';
import { SourceTables } from '@/components/business';
import { formatDate, titleCase } from '@/lib/format';
import { outcomeTone } from '@/lib/business';

const OUTCOMES = ['success', 'failure', 'mixed', 'pending'];

export default function BusinessDecisionsPage() {
  const [q, setQ] = useState('');
  const [outcome, setOutcome] = useState('');
  const dq = useDebounced(q);
  const state = useAsync(() => api.business.decisions({ q: dq || undefined, outcome_class: outcome || undefined, limit: 200 }), [dq, outcome]);
  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-base font-semibold">Decision history{state.data ? <span className="ml-2 text-xs font-normal text-slate-500">{state.data.count} decisions to {formatDate(state.data.as_of)}</span> : null}</h2>
        <div className="flex w-full flex-wrap items-end gap-3 sm:w-auto">
          <div className="min-w-0 flex-1 sm:w-64 sm:flex-none">
            <label htmlFor="dec-q" className="label">Search decisions and discussions</label>
            <input id="dec-q" type="search" className="input" placeholder="e.g. supplier, discount, courier" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <div className="w-40"><Select label="Outcome" value={outcome} onChange={setOutcome}
            options={[{ value: '', label: 'All outcomes' }, ...OUTCOMES.map((o) => ({ value: o, label: titleCase(o) }))]} /></div>
        </div>
      </div>
      <Async state={state} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <>
            <Card testId="biz-decisions">
              <ul className="divide-y divide-slate-100">
                {d.items.map((x) => (
                  <li key={x.id} className="py-3">
                    <Link href={`/business/decisions/${x.id}`} className="block rounded-md hover:bg-slate-50" data-testid="biz-decision-link">
                      <span className="flex flex-wrap items-center gap-2">
                        {x.outcome_class && <Badge tone={outcomeTone(x.outcome_class)}>{titleCase(x.outcome_class)}</Badge>}
                        <span className="font-medium text-indigo-700">{x.title}</span>
                      </span>
                      <span className="mt-0.5 block text-xs text-slate-500">
                        {formatDate(x.date)} · {x.category || x.department} · {x.owner.name}{x.owner.title ? ` (${x.owner.title})` : ''}
                        {x.discussion_posts > 0 && <span className="ml-1 inline-flex items-center gap-0.5"> · <MessagesSquare className="h-3 w-3" aria-hidden /> {x.discussion_posts} posts</span>}
                      </span>
                      {(x.problem || x.rationale) && <span className="mt-1 line-clamp-2 block text-sm text-slate-600">{x.problem || x.rationale}</span>}
                    </Link>
                  </li>
                ))}
              </ul>
              <EvidenceChips evidence={d.evidence.slice(0, 6)} />
            </Card>
            <SourceTables sources={d.sources ?? ['decisions', 'employees', 'discussions']} />
          </>
        )}
      </Async>
    </>
  );
}
