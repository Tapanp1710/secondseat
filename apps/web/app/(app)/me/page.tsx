'use client';
import { useState } from 'react';
import { api } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { workspaceErrorKind } from '@/lib/workspace';
import { Card, ErrorBox, Loading, PageHeader } from '@/components/ui';
import {
  AddWorkNote, AskAboutMyWork, BlockersView, ClientRequestsView, CommitmentsView, DeadlinesView, HandoverView, JournalView,
  PermissionDenied, ProfileView, SectionAsync, TasksView, UnlinkedAccount, WeeklySummaryView,
} from '@/components/Workspace';

function Workspace() {
  const weekly = useAsync(() => api.meWeeklySummary(), []);
  const tasks = useAsync(() => api.meTasks('open'), []);
  const blockers = useAsync(() => api.meBlockers(), []);
  const commitments = useAsync(() => api.meCommitments('open'), []);
  const deadlines = useAsync(() => api.meDeadlines(), []);
  const requests = useAsync(() => api.meClientRequests(), []);
  const journal = useAsync(() => api.meJournal(50), []);
  const projects = useAsync(() => api.meProjects(), []);
  const [handoverOn, setHandoverOn] = useState(false);
  const handover = useAsync(() => api.meHandover(), [], handoverOn);

  return (
    <div className="space-y-4">
      <Card title="Weekly summary" testId="me-weekly-card"
        actions={<button className="btn-secondary !py-1" onClick={weekly.reload}>Refresh</button>}>
        <SectionAsync state={weekly}>{(d) => <WeeklySummaryView d={d} />}</SectionAsync>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="My tasks" testId="me-tasks-card">
          <SectionAsync state={tasks} isEmpty={(d) => d.items.length === 0} empty="No open tasks.">{(d) => <TasksView items={d.items} />}</SectionAsync>
        </Card>
        <Card title="Blockers" testId="me-blockers-card">
          <SectionAsync state={blockers} isEmpty={(d) => d.items.length === 0} empty="Nothing is blocking your work.">{(d) => <BlockersView items={d.items} />}</SectionAsync>
        </Card>
        <Card title="Commitments" testId="me-commitments-card">
          <SectionAsync state={commitments} isEmpty={(d) => d.items.length === 0} empty="No open commitments.">{(d) => <CommitmentsView items={d.items} />}</SectionAsync>
        </Card>
        <Card title="Upcoming deadlines" testId="me-deadlines-card">
          <SectionAsync state={deadlines} isEmpty={(d) => d.items.length === 0} empty="No deadlines in the next two weeks.">{(d) => <DeadlinesView items={d.items} />}</SectionAsync>
        </Card>
      </div>

      <Card title="Client requests" testId="me-client-requests-card">
        <SectionAsync state={requests} isEmpty={(d) => d.items.length === 0} empty="No client requests on your projects.">{(d) => <ClientRequestsView items={d.items} />}</SectionAsync>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Add a note" testId="me-add-note-card">
          {projects.error && workspaceErrorKind(projects.error) === 'other' && <div className="mb-3"><ErrorBox error={projects.error} onRetry={projects.reload} /></div>}
          <AddWorkNote projects={projects.data?.items ?? []} onCreated={() => { journal.reload(); weekly.reload(); }} />
        </Card>
        <AskAboutMyWork />
      </div>

      <Card title="Recent work history" testId="me-journal-card">
        <SectionAsync state={journal} isEmpty={(d) => d.items.length === 0} empty="No work history recorded yet.">{(d) => <JournalView items={d.items} />}</SectionAsync>
      </Card>

      <Card title="Handover" testId="me-handover-card"
        actions={<button className="btn-secondary !py-1" data-testid="me-handover-load"
          onClick={() => (handoverOn ? handover.reload() : setHandoverOn(true))}>{handoverOn ? 'Refresh' : 'Prepare handover'}</button>}>
        {handoverOn
          ? <SectionAsync state={handover}>{(d) => <HandoverView d={d} />}</SectionAsync>
          : <p className="text-sm text-slate-500">Prepare a record-based handover of your projects, open work, commitments and anything others are waiting on.</p>}
      </Card>
    </div>
  );
}

export default function MyWorkPage() {
  const profile = useAsync(() => api.meProfile(), []);
  const kind = profile.error ? workspaceErrorKind(profile.error) : null;
  return (
    <div className="min-w-0">
      <PageHeader title="My work" subtitle="Your tasks, commitments and work history — from records, with the basis of each item shown." />
      {profile.loading && !profile.data ? <Loading />
        : kind === 'unmapped' ? <UnlinkedAccount message={profile.error?.message} />
        : kind === 'forbidden' ? <PermissionDenied message={profile.error?.message} />
        : profile.error ? <ErrorBox error={profile.error} onRetry={profile.reload} />
        : profile.data ? (
          <div className="space-y-4">
            <Card title="Personal overview" testId="me-overview-card"><ProfileView d={profile.data} /></Card>
            <Workspace />
          </div>
        ) : null}
    </div>
  );
}
