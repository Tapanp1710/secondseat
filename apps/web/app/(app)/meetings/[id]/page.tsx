'use client';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { ArrowLeft } from 'lucide-react';
import { api } from '@/lib/api';
import type { MeetingSession } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { meetingErrorKind } from '@/lib/meetings';
import { Card, ErrorBox, Loading, PageHeader } from '@/components/ui';
import { PermissionDenied, SectionAsync, UnlinkedAccount } from '@/components/Workspace';
import { LiveCapture } from '@/components/LiveCapture';
import {
  CapturesView, Composer, EndMeeting, MeetImport, MeetingHeader, ParticipantsView, PrivateView, SharedView, TranscriptView,
} from '@/components/Meetings';

function Session({ s, reloadSession }: { s: MeetingSession; reloadSession: () => void }) {
  const insights = useAsync(() => api.meetingInsights(s.id), [s.id]);
  const shared = useAsync(() => api.meetingSharedView(s.id), [s.id]);
  const transcript = useAsync(() => api.meetingTranscript(s.id), [s.id]);
  const captures = useAsync(() => api.meetingCaptures(s.id), [s.id], s.is_organiser);
  const refresh = () => { insights.reload(); shared.reload(); transcript.reload(); if (s.is_organiser) captures.reload(); };
  const live = s.status === 'active' && s.mode !== 'off';

  return (
    <div className="space-y-4">
      <Card title="Meeting" testId="meeting-header-card" actions={
        <div className="flex flex-wrap gap-2">
          <button className="btn-secondary !py-1" onClick={() => { reloadSession(); refresh(); }}>Refresh</button>
        </div>
      }>
        <MeetingHeader s={s} />
        {s.is_organiser && s.status === 'active' && <div className="mt-3"><EndMeeting s={s} onEnded={() => { reloadSession(); refresh(); }} /></div>}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Said to the meeting" testId="shared-card">
          <SectionAsync state={shared}>{(d) => <SharedView items={d.items} note={d.note} mode={s.mode} />}</SectionAsync>
        </Card>
        <Card title="Private to you" testId="private-card" className="ring-1 ring-indigo-200">
          <SectionAsync state={insights}>{(d) => <PrivateView items={d.items} />}</SectionAsync>
        </Card>
      </div>

      {s.is_organiser && live && (
        <Card title="Live capture" testId="live-card" className="ring-1 ring-red-100">
          <LiveCapture s={s} onActivity={() => { refresh(); reloadSession(); }} />
        </Card>
      )}

      {s.is_organiser && live && (
        <Card title="Add to the transcript" testId="composer-card">
          <Composer s={s} onSent={() => { refresh(); reloadSession(); }} />
          <div className="mt-4 border-t border-slate-100 pt-4"><MeetImport s={s} onImported={() => { refresh(); reloadSession(); }} /></div>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Transcript" testId="transcript-card">
          <SectionAsync state={transcript}>{(d) => <TranscriptView items={d.items}
            mapping={s.is_organiser && s.mode !== 'off' ? { sessionId: s.id, participants: s.participants, onMapped: () => { transcript.reload(); if (s.is_organiser) captures.reload(); } } : undefined} />}</SectionAsync>
        </Card>
        <div className="min-w-0 space-y-4">
          <Card title="Participants" testId="participants-card"><ParticipantsView items={s.participants} /></Card>
          {s.is_organiser && (
            <Card title="Captured — needs your confirmation" testId="captures-card">
              <SectionAsync state={captures}>{(d) => <CapturesView items={d.items} sessionId={s.id} canDecide={s.is_organiser} onDecided={captures.reload} />}</SectionAsync>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

export default function MeetingPage() {
  const params = useParams<{ id: string }>();
  const id = String(params?.id ?? '');
  const session = useAsync(() => api.meeting(id), [id]);
  const kind = session.error ? meetingErrorKind(session.error) : null;
  return (
    <div className="min-w-0">
      <Link href="/meetings" className="mb-2 inline-flex items-center gap-1 text-sm text-indigo-700 hover:underline"><ArrowLeft className="h-4 w-4" aria-hidden /> All meetings</Link>
      <PageHeader title={session.data?.title ?? 'Meeting'} subtitle="Meeting companion" />
      {session.loading && !session.data ? <Loading />
        : kind === 'unmapped' ? <UnlinkedAccount message={session.error?.message} />
        : kind === 'forbidden' ? <PermissionDenied message={session.error?.message} />
        : kind === 'not_found' ? <PermissionDenied message="This meeting doesn't exist or isn't visible to you." />
        : session.error && !session.data ? <ErrorBox error={session.error} onRetry={session.reload} />
        : session.data ? <Session s={session.data} reloadSession={session.reload} />
        : null}
    </div>
  );
}
