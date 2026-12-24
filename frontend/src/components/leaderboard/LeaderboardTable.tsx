import type { LeaderboardEntry } from "../../types/engagement";
import { Card } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { ErrorState } from "../ui/ErrorState";
import { TrophyIcon } from "../ui/Icons";
import { LoadingIndicator } from "../ui/LoadingIndicator";
import { LeaderboardHeader } from "./LeaderboardHeader";
import { LeaderboardRow } from "./LeaderboardRow";

export interface LeaderboardTableProps {
  entries: LeaderboardEntry[];
  currentUserId: string | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  title?: string;
  subtitle?: string;
}

export function LeaderboardTable({
  entries,
  currentUserId,
  loading,
  error,
  onRetry,
  title,
  subtitle,
}: LeaderboardTableProps) {
  return (
    <Card className="flex flex-col gap-4">
      <LeaderboardHeader
        title={title}
        subtitle={subtitle}
        entryCount={entries.length}
        loading={loading}
        onRefresh={onRetry}
      />

      {loading && entries.length === 0 ? (
        <div className="py-8 flex justify-center">
          <LoadingIndicator label="Loading leaderboard..." />
        </div>
      ) : error && entries.length === 0 ? (
        <ErrorState title="Leaderboard unavailable" description={error} onRetry={onRetry} />
      ) : entries.length === 0 ? (
        <EmptyState
          icon={<TrophyIcon className="h-5 w-5" />}
          title="No standings yet"
          description="Rankings appear automatically as soon as the first over with fan predictions settles."
        />
      ) : (
        <div className="overflow-x-auto rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)]">
          <table className="w-full border-collapse text-left text-[var(--kb-text-sm)]">
            <thead className="bg-[var(--kb-bg-secondary)] text-[var(--kb-text-xs)] uppercase tracking-wider text-[var(--kb-text-muted)]">
              <tr>
                <th scope="col" className="px-3 py-2.5 font-semibold">
                  Rank
                </th>
                <th scope="col" className="px-3 py-2.5 font-semibold">
                  Fan
                </th>
                <th scope="col" className="px-3 py-2.5 text-right font-semibold">
                  Pts
                </th>
                <th scope="col" className="px-3 py-2.5 text-right font-semibold">
                  Exact
                </th>
                <th scope="col" className="px-3 py-2.5 text-right font-semibold">
                  Adj
                </th>
                <th scope="col" className="px-3 py-2.5 text-right font-semibold">
                  Settled
                </th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <LeaderboardRow
                  key={entry.userId}
                  entry={entry}
                  isCurrentUser={currentUserId !== null && entry.userId === currentUserId}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
