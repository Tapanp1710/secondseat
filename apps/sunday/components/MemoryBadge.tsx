'use client';
import { Badge } from '@/components/ui';
import { memoryStatusInfo } from '@/lib/sunday';

export function MemoryBadge({ status }: { status: string }) {
  const s = memoryStatusInfo(status);
  return <Badge tone={s.tone} title={s.hint}>{s.label}</Badge>;
}
