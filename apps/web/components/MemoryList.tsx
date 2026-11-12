'use client';
import { api, type MemoryItem } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Badge, Drawer, EvidenceChips } from './ui';
import { formatDate, titleCase, toText } from '@/lib/format';

const kindTone: Record<string, 'indigo' | 'amber' | 'emerald' | 'slate' | 'red'> = {
  decision: 'indigo', meeting: 'slate', commitment: 'amber', event: 'emerald',
};

export function MemoryList({ items, onSelect }: { items: MemoryItem[]; onSelect?: (m: MemoryItem) => void }) {
  return (
    <ul className="divide-y divide-slate-100" data-testid="memory-list">
      {items.map((m) => (
        <li key={`${m.kind}-${m.id}`} className="py-3">
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Badge tone={kindTone[m.kind] ?? 'slate'}>{titleCase(m.kind)}</Badge>
            <span>{formatDate(m.occurred_at)}</span>
            {m.department && <span>· {m.department}</span>}
          </div>
          {onSelect ? (
            <button className="mt-1 text-left text-sm font-medium text-indigo-700 hover:underline" onClick={() => onSelect(m)}>{m.title}</button>
          ) : <p className="mt-1 text-sm font-medium">{m.title}</p>}
          <p className="mt-0.5 line-clamp-2 text-sm text-slate-600">{m.description}</p>
        </li>
      ))}
    </ul>
  );
}

function evidenceList(v: unknown) {
  return Array.isArray(v) ? (v as { table: string; label: string; value?: string | number }[]).filter((e) => e && typeof e === 'object' && 'label' in e) : [];
}

export function MemoryDrawer({ item, onClose, onSelect }: { item: MemoryItem | null; onClose: () => void; onSelect?: (m: MemoryItem) => void }) {
  const state = useAsync(() => api.memoryItem(item!.id), [item?.id, item?.kind], !!item);
  return (
    <Drawer open={!!item} onClose={onClose} title={item?.title ?? ''}>
      {item && (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Badge tone={kindTone[item.kind] ?? 'slate'}>{titleCase(item.kind)}</Badge>
            <span>{formatDate(item.occurred_at)}</span>{item.department && <span>· {item.department}</span>}
          </div>
          <p className="whitespace-pre-wrap text-slate-700">{item.description}</p>
          {item.outcome && <div><h3 className="text-xs font-semibold uppercase text-slate-500">Outcome</h3><p>{item.outcome}</p></div>}
          {!!item.entities && toText(item.entities) !== '' && toText(item.entities) !== '[]' && toText(item.entities) !== '{}' && (
            <div><h3 className="text-xs font-semibold uppercase text-slate-500">Entities</h3><p className="break-words text-slate-700">{toText(item.entities)}</p></div>
          )}
          {evidenceList(item.evidence).length > 0 ? (
            <div><h3 className="text-xs font-semibold uppercase text-slate-500">Evidence</h3><EvidenceChips evidence={evidenceList(item.evidence) as never} /></div>
          ) : !!item.evidence && toText(item.evidence) !== '[]' && (
            <div><h3 className="text-xs font-semibold uppercase text-slate-500">Evidence</h3><p className="break-words text-slate-700">{toText(item.evidence)}</p></div>
          )}
          <p className="text-xs text-slate-400">Source: {item.source_table} #{item.source_id}</p>
          <div>
            <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">Linked items</h3>
            <Async state={state} isEmpty={(d) => d.linked.length === 0}>
              {(d) => <MemoryList items={d.linked} onSelect={onSelect} />}
            </Async>
          </div>
        </div>
      )}
    </Drawer>
  );
}
