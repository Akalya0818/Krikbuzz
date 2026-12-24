import { cn } from "../../lib/cn";

export interface OversDisplayProps {
  overs: string;
  className?: string;
}

export function OversDisplay({ overs, className }: OversDisplayProps) {
  return (
    <span
      className={cn(
        "kb-tabular inline-flex items-baseline gap-1 font-[var(--kb-font-mono)] text-[var(--kb-text-sm)] font-medium text-[var(--kb-text-secondary)]",
        className,
      )}
    >
      <span>{overs}</span>
      <span className="font-[var(--kb-font-sans)] text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
        ov
      </span>
    </span>
  );
}
