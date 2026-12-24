import { RefreshIcon, TrophyIcon } from "../ui/Icons";
import { IconButton } from "../ui/IconButton";

export interface LeaderboardHeaderProps {
  title?: string;
  subtitle?: string;
  entryCount: number;
  loading?: boolean;
  onRefresh?: () => void;
}

export function LeaderboardHeader({
  title = "Match Leaderboard",
  subtitle = "Live standings computed by the backend (sequential tie-break).",
  entryCount,
  loading = false,
  onRefresh,
}: LeaderboardHeaderProps) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <TrophyIcon className="h-5 w-5 text-[var(--kb-accent-primary)] shrink-0" />
          <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)] truncate">
            {title}
          </h3>
        </div>
        <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
          {subtitle} · <span className="kb-tabular">{entryCount}</span> ranked
        </p>
      </div>
      {onRefresh && (
        <IconButton
          label="Refresh leaderboard"
          onClick={onRefresh}
          disabled={loading}
          className="shrink-0"
        >
          <RefreshIcon className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
        </IconButton>
      )}
    </div>
  );
}
