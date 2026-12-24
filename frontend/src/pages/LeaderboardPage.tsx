import { PageContainer } from "../components/layout/PageContainer";
import { SectionHeading } from "../components/layout/SectionHeading";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { TrophyIcon } from "../components/ui/Icons";
import type { AppRoute } from "../lib/router";

export interface LeaderboardPageProps {
  onNavigate: (route: AppRoute) => void;
}

export function LeaderboardPage({ onNavigate }: LeaderboardPageProps) {
  return (
    <PageContainer size="narrow" className="flex flex-col gap-6">
      <SectionHeading
        eyebrow="Fan Challenge"
        title="Leaderboard"
        description="Over-runs bucket predictions and live competition rankings."
      />
      <EmptyState
        icon={<TrophyIcon className="h-6 w-6" />}
        title="Predictions & leaderboard arrive in Module 16"
        description="This destination is wired in the app shell and ready for the live predictions and rankings UI. No placeholder standings are fabricated."
        action={
          <Button variant="secondary" onClick={() => onNavigate({ name: "home" })}>
            Back to Home
          </Button>
        }
      />
    </PageContainer>
  );
}
