import type { PredictionItem } from "../../types/engagement";
import { PredictionStatusBadge } from "./PredictionStatusBadge";

export interface PredictionResultProps {
  prediction: PredictionItem;
}

export function PredictionResult({ prediction }: PredictionResultProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3.5 py-2.5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 min-w-0">
        <span className="kb-tabular text-[var(--kb-text-xs)] font-semibold text-[var(--kb-text-secondary)]">
          Cycle {prediction.cycle} · Inn {prediction.innings} · Over {prediction.over}
        </span>
        <span className="rounded-[var(--kb-radius-pill)] border border-[var(--kb-border-strong)] bg-[var(--kb-surface-elevated)] px-2 py-0.5 kb-tabular text-[var(--kb-text-xs)] font-semibold text-[var(--kb-text-primary)]">
          Pick: {prediction.bucket}
        </span>
        <PredictionStatusBadge status={prediction.status} />
      </div>

      <div className="flex items-center gap-3 kb-tabular text-[var(--kb-text-xs)]">
        {prediction.status === "settled" && prediction.actualRuns !== null && (
          <span className="text-[var(--kb-text-muted)]">
            Actual:{" "}
            <span className="font-semibold text-[var(--kb-text-primary)]">
              {prediction.actualRuns} ({prediction.actualBucket})
            </span>
          </span>
        )}
        {prediction.status === "settled" && prediction.points !== null ? (
          <span
            className={
              prediction.points >= 10
                ? "font-bold text-[var(--kb-success)]"
                : prediction.points > 0
                  ? "font-bold text-[var(--kb-accent-secondary)]"
                  : "font-semibold text-[var(--kb-text-muted)]"
            }
          >
            +{prediction.points} pts
          </span>
        ) : prediction.status === "void" ? (
          <span className="text-[var(--kb-text-muted)]">No result</span>
        ) : (
          <span className="text-[var(--kb-text-muted)]">Awaiting over</span>
        )}
      </div>
    </div>
  );
}
