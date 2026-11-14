'use client';
import { useState } from 'react';
import { Plus } from 'lucide-react';
import { api } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { meetingErrorKind } from '@/lib/meetings';
import { Card, ErrorBox, Loading, PageHeader } from '@/components/ui';
import { PermissionDenied, SectionAsync, UnlinkedAccount } from '@/components/Workspace';
import { MeetingList, StartMeeting } from '@/components/Meetings';
import { FollowThroughView, MeetingPrepCard } from '@/components/MeetingFollowThrough';

function StartCard({ onCancel }: { onCancel: () => void }) {
  const projects = useAsync(() => api.meProjects(), []);
  const requests = useAsync(() => api.meClientRequests(), []);
  // Only managers can list their team; for everyone else this fails quietly and typed names are used instead.
  const team = useAsync(() => api.teamOverview(), []);
  const loading = (projects.loading && !projects.data) || (requests.loading && !requests.data) || (team.loading && !team.data && !team.error);
  return (
    <Card title="Start a meeting" testId="start-meeting-card">
      {loading ? <Loading /> : (
        <div className="space-y-3">
          {projects.error && <ErrorBox error={projects.error} onRetry={projects.reload} />}
          {requests.error && <ErrorBox error={requests.error} onRetry={requests.reload} />}
          <StartMeeting projects={projects.data?.items ?? []} requests={requests.data?.items ?? []} colleagues={team.data?.people ?? []} onCancel={onCancel} />
        </div>
      )}
    </Card>
  );
}

function PrepCard() {
  const projects = useAsync(() => api.meProjects(), []);
  if (projects.loading && !projects.data) return <Card title="Prepare for a meeting"><Loading /></Card>;
  if (projects.error) return <Card title="Prepare for a meeting"><ErrorBox error={projects.error} onRetry={projects.reload} /></Card>;
  return <MeetingPrepCard projects={projects.data?.items ?? []} />;
}

export default function MeetingsPage() {
  const list = useAsync(() => api.meetings(), []);
  const follow = useAsync(() => api.meetingFollowThrough(), []);
  const [starting, setStarting] = useState(false);
  const kind = list.error ? meetingErrorKind(list.error) : null;
  const linked = !kind || kind === 'other' || kind === 'not_found';
  return (
    <div className="min-w-0">
      <PageHeader title="Meetings" subtitle="SecondSeat as your meeting companion — you choose the type of meeting and confirm consent before anything is processed."
        actions={linked && !starting && list.data ? (
          <button className="btn-primary" onClick={() => setStarting(true)} data-testid="start-meeting-open"><Plus className="h-4 w-4" aria-hidden /> Start a meeting</button>
        ) : undefined} />
      {list.loading && !list.data ? <Loading />
        : kind === 'unmapped' ? <UnlinkedAccount message={list.error?.message} />
        : kind === 'forbidden' ? <PermissionDenied message={list.error?.message} />
        : (
          <div className="space-y-4">
            {starting && <StartCard onCancel={() => setStarting(false)} />}
            <Card title="My meetings" testId="meetings-card" actions={<button className="btn-secondary !py-1" onClick={list.reload}>Refresh</button>}>
              <SectionAsync state={list} isEmpty={(d) => d.items.length === 0} empty="No meetings yet. Start one when you're about to meet.">
                {(d) => <MeetingList items={d.items} />}
              </SectionAsync>
            </Card>
            <Card title="Follow-through" testId="follow-through-card" actions={<button className="btn-secondary !py-1" onClick={follow.reload}>Refresh</button>}>
              <SectionAsync state={follow} empty="Nothing outstanding from your meetings.">
                {(d) => <FollowThroughView d={d} onChanged={follow.reload} />}
              </SectionAsync>
            </Card>
            <PrepCard />
          </div>
        )}
    </div>
  );
}
