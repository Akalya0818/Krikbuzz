export interface SummaryHighlightProps {
  index: number;
  text: string;
}

export function SummaryHighlight({ index, text }: SummaryHighlightProps) {
  return (
    <li className="flex items-start gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3.5 py-2.5">
      <span
        aria-hidden="true"
        className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[var(--kb-radius-pill)] border border-[var(--kb-accent-primary)]/40 bg-[var(--kb-accent-primary-muted)] kb-tabular text-[var(--kb-text-xs)] font-bold text-[var(--kb-accent-primary)]"
      >
        {index + 1}
      </span>
      <span className="text-[var(--kb-text-sm)] leading-relaxed text-[var(--kb-text-primary)]">
        {text}
      </span>
    </li>
  );
}
