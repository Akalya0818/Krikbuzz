import { cn } from "../../lib/cn";
import type { PredictionBucket } from "../../types/engagement";

export interface PredictionOptionProps {
  bucket: PredictionBucket;
  selected: boolean;
  disabled?: boolean;
  onSelect: (bucket: PredictionBucket) => void;
}

const BUCKET_META: Record<PredictionBucket, { label: string; caption: string }> = {
  "0-5": { label: "0–5 runs", caption: "Quiet / wicket over" },
  "6-10": { label: "6–10 runs", caption: "Steady scoring" },
  "11+": { label: "11+ runs", caption: "Big over" },
};

export function PredictionOption({
  bucket,
  selected,
  disabled = false,
  onSelect,
}: PredictionOptionProps) {
  const meta = BUCKET_META[bucket];
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      disabled={disabled}
      onClick={() => onSelect(bucket)}
      className={cn(
        "flex flex-col items-start gap-1 rounded-[var(--kb-radius-sm)] border p-3.5 text-left transition-colors duration-[var(--kb-transition-fast)] cursor-pointer",
        "disabled:opacity-50 disabled:cursor-not-allowed",
        selected
          ? "border-[var(--kb-accent-primary)] bg-[var(--kb-accent-primary-muted)] text-[var(--kb-text-primary)]"
          : "border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] text-[var(--kb-text-secondary)] hover:border-[var(--kb-border-strong)] hover:bg-[var(--kb-surface-elevated)]",
      )}
    >
      <span className="kb-tabular text-[var(--kb-text-body)] font-semibold text-[var(--kb-text-primary)]">
        {meta.label}
      </span>
      <span className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">{meta.caption}</span>
    </button>
  );
}
