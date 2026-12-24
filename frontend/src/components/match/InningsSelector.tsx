import type { KeyboardEvent } from "react";
import { cn } from "../../lib/cn";
import type { InningsDetail } from "../../types/match";

export interface InningsSelectorProps {
  innings: InningsDetail[];
  selectedInningsNo: number;
  onSelect: (inningsNo: number) => void;
}

export function InningsSelector({
  innings,
  selectedInningsNo,
  onSelect,
}: InningsSelectorProps) {
  if (innings.length <= 1) return null;

  const handleKeyDown = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let nextIndex: number | null = null;
    if (e.key === "ArrowRight") nextIndex = (index + 1) % innings.length;
    else if (e.key === "ArrowLeft") nextIndex = (index - 1 + innings.length) % innings.length;
    else if (e.key === "Home") nextIndex = 0;
    else if (e.key === "End") nextIndex = innings.length - 1;
    if (nextIndex === null) return;
    e.preventDefault();
    onSelect(innings[nextIndex].inningsNo);
    const tablist = e.currentTarget.parentElement;
    const tabs = tablist?.querySelectorAll<HTMLButtonElement>('[role="tab"]');
    tabs?.[nextIndex]?.focus();
  };

  return (
    <div
      role="tablist"
      aria-label="Innings selector"
      className="flex flex-wrap items-center gap-2"
    >
      {innings.map((inn, index) => {
        const active = inn.inningsNo === selectedInningsNo;
        return (
          <button
            key={inn.inningsNo}
            type="button"
            role="tab"
            tabIndex={active ? 0 : -1}
            aria-selected={active}
            onClick={() => onSelect(inn.inningsNo)}
            onKeyDown={(e) => handleKeyDown(e, index)}
            className={cn(
              "inline-flex min-h-11 items-center gap-2 rounded-[var(--kb-radius-sm)] border px-4 py-2 text-[var(--kb-text-sm)] font-medium transition-colors duration-[var(--kb-transition-fast)] cursor-pointer",
              active
                ? "border-[var(--kb-accent-primary)] bg-[var(--kb-accent-primary-muted)] text-[var(--kb-accent-primary)]"
                : "border-[var(--kb-border)] bg-[var(--kb-surface)] text-[var(--kb-text-secondary)] hover:bg-[var(--kb-surface-elevated)] hover:text-[var(--kb-text-primary)]",
            )}
          >
            <span>
              Inn {inn.inningsNo} · {inn.battingTeam.shortCode}
            </span>
            <span className="kb-tabular font-[var(--kb-font-mono)] text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
              {inn.totalRuns}/{inn.wickets} ({inn.overs})
            </span>
            <span className="rounded-[var(--kb-radius-pill)] border border-current/25 px-1.5 py-0.5 text-[0.625rem] font-semibold uppercase tracking-wider">
              {inn.status === "in_progress" ? "Live" : "Done"}
            </span>
          </button>
        );
      })}
    </div>
  );
}
