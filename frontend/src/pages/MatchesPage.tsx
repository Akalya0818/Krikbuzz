import { PageContainer } from "../components/layout/PageContainer";
import { SectionHeading } from "../components/layout/SectionHeading";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { MatchesIcon } from "../components/ui/Icons";
import type { AppRoute } from "../lib/router";

export interface MatchesPageProps {
  onNavigate: (route: AppRoute) => void;
}

export function MatchesPage({ onNavigate }: MatchesPageProps) {
  return (
    <PageContainer size="narrow" className="flex flex-col gap-6">
      <SectionHeading
        eyebrow="Live Centre"
        title="Matches"
        description="Real-time scoreboard, scorecards, and ball-by-ball timeline."
      />
      <EmptyState
        icon={<MatchesIcon className="h-6 w-6" />}
        title="Match centre arrives in Module 15"
        description="This navigation destination is reserved in the responsive app shell. Live match data will connect directly to the FastAPI and WebSocket backend in the next module."
        action={
          <Button variant="secondary" onClick={() => onNavigate("/")}>
            Back to Home
          </Button>
        }
      />
    </PageContainer>
  );
}
