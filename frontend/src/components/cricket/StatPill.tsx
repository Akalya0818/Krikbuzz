import { cn } from "../../lib/cn";

export interface StatPillProps {
  label: string;
  value: string | number;
  className?: string;
}

export function StatPill({ label, value, className }: StatPillProps) {
  return (
    <div
      className={cn(
        "flex flex-col gap-0.5 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-2",
        className,
      )}
    >
      <span className="text-[0.6875rem] font-medium uppercase tracking-wider text-[var(--kb-text-muted)]">
        {label}
      </span>
      <span className="kb-tabular font-[var(--kb-font-mono)] text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
        {value}
      </span>
    </div>
  );
}
