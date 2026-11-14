'use client';
import Link from 'next/link';
import { Target } from 'lucide-react';
import { api } from '@/lib/api';
import type { TeamOverview } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { teamAccess } from '@/lib/team';
import { Card, ErrorBox, Loading, PageHeader } from '@/components/ui';
import { SectionAsync, UnlinkedAccount } from '@/components/Workspace';
import {
  NoTeam, TeamApprovalsView, TeamPeopleView, TeamProjectsView, TeamRisksView, TeamSummaryView,
} from '@/components/Team';

function Console({ overview, reloadOverview }: { overview: TeamOverview; reloadOverview: () => void }) {
  const summary = useAsync(() => api.teamSummary(), []);
  const projects = useAsync(() => api.teamProjects(), []);
  const risks = useAsync(() => api.teamRisks(), []);
  const approvals = useAsync(() => api.teamApprovals(), []);

  const afterDecision = () => { approvals.reload(); projects.reload(); risks.reload(); summary.reload(); };

  return (
    <div className="space-y-4">
      <Card title="Team summary" testId="team-summary-card"
        actions={<button className="btn-secondary !py-1" onClick={summary.reload}>Refresh</button>}>
        <SectionAsync state={summary}>{(d) => <TeamSummaryView d={d} />}</SectionAsync>
      </Card>

      <Card title="Projects" testId="team-projects-card">
        <SectionAsync state={projects}>{(d) => <TeamProjectsView d={d} />}</SectionAsync>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Delivery risks" testId="team-risks-card">
          <SectionAsync state={risks}>{(d) => <TeamRisksView d={d} />}</SectionAsync>
        </Card>
        <Card title="People and workload" testId="team-people-card"
          actions={<button className="btn-secondary !py-1" onClick={reloadOverview}>Refresh</button>}>
          <TeamPeopleView d={overview} />
        </Card>
      </div>

      <Card title="Approval queue" testId="team-approvals-card">
        <SectionAsync state={approvals}>{(d) => <TeamApprovalsView d={d} onDecided={afterDecision} />}</SectionAsync>
      </Card>

      <Card title="Track record" testId="team-forecasts-card">
        <Link href="/predictions" className="inline-flex items-center gap-2 text-sm font-medium text-indigo-700 hover:underline" data-testid="team-forecasts-link">
          <Target className="h-4 w-4" aria-hidden /> Forecasts vs actuals (organisation track record)
        </Link>
      </Card>
    </div>
  );
}

export default function TeamPage() {
  const overview = useAsync(() => api.teamOverview(), []);
  const access = teamAccess(overview.error);
  return (
    <div className="min-w-0">
      <PageHeader title="My team" subtitle="Your reporting line's projects, risks, workload and pending scope decisions — from records, with the rule and evidence for each item." />
      {overview.loading && !overview.data ? <Loading />
        : access === 'unlinked' ? <UnlinkedAccount message={overview.error?.message} />
        : access === 'no_team' ? <NoTeam message={overview.error?.message} />
        : overview.error && !overview.data ? <ErrorBox error={overview.error} onRetry={overview.reload} />
        : overview.data ? <Console overview={overview.data} reloadOverview={overview.reload} />
        : null}
    </div>
  );
}
