import { cn } from "../../lib/cn";
import type { LeaderboardEntry } from "../../types/engagement";

export interface LeaderboardRowProps {
  entry: LeaderboardEntry;
  isCurrentUser: boolean;
}

function rankBadgeClass(rank: number): string {
  if (rank === 1) {
    return "border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] text-[var(--kb-warning)]";
  }
  if (rank === 2) {
    return "border-[var(--kb-border-strong)] bg-[var(--kb-surface-elevated)] text-[var(--kb-text-primary)]";
  }
  if (rank === 3) {
    return "border-[var(--kb-accent-secondary)]/40 bg-[var(--kb-accent-secondary-muted)] text-[var(--kb-accent-secondary)]";
  }
  return "border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] text-[var(--kb-text-muted)]";
}

export function LeaderboardRow({ entry, isCurrentUser }: LeaderboardRowProps) {
  return (
    <tr
      data-current-user={isCurrentUser ? "true" : undefined}
      className={cn(
        "border-t border-[var(--kb-border)] transition-colors",
        isCurrentUser
          ? "bg-[var(--kb-accent-primary-muted)]"
          : "hover:bg-[var(--kb-surface-elevated)]/60",
      )}
    >
      <td className="px-3 py-2.5 whitespace-nowrap">
        <span
          className={cn(
            "inline-flex h-6 min-w-6 items-center justify-center rounded-[var(--kb-radius-pill)] border px-1.5 kb-tabular text-[var(--kb-text-xs)] font-bold",
            rankBadgeClass(entry.rank),
          )}
        >
          {entry.rank}
        </span>
      </td>
      <td className="px-3 py-2.5 min-w-[9rem]">
        <div className="flex items-center gap-2">
          <span className="truncate font-medium text-[var(--kb-text-primary)]">{entry.name}</span>
          {isCurrentUser && (
            <span className="rounded-[var(--kb-radius-pill)] border border-[var(--kb-accent-primary)]/50 bg-[var(--kb-accent-primary-muted)] px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--kb-accent-primary)]">
              You
            </span>
          )}
        </div>
      </td>
      <td className="px-3 py-2.5 text-right kb-tabular font-bold text-[var(--kb-text-primary)] whitespace-nowrap">
        {entry.totalPoints}
      </td>
      <td className="px-3 py-2.5 text-right kb-tabular text-[var(--kb-text-secondary)] whitespace-nowrap">
        {entry.exactHits}
      </td>
      <td className="px-3 py-2.5 text-right kb-tabular text-[var(--kb-text-secondary)] whitespace-nowrap">
        {entry.adjacentHits}
      </td>
      <td className="px-3 py-2.5 text-right kb-tabular text-[var(--kb-text-muted)] whitespace-nowrap">
        {entry.settledCount}
      </td>
    </tr>
  );
}
