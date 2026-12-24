import type { CommentaryEntry } from "../../types/ai";
import { Badge } from "../ui/Badge";

export interface CommentaryItemProps {
  entry: CommentaryEntry;
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

export function CommentaryItem({ entry }: CommentaryItemProps) {
  const isAi = entry.source === "ai";
  const timeLabel = formatTime(entry.updatedAt || entry.createdAt);

  return (
    <article
      className="flex flex-col gap-1.5 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3.5 py-2.5"
      data-commentary-source={isAi ? "ai" : "template"}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="kb-tabular text-[var(--kb-text-xs)] font-semibold text-[var(--kb-text-secondary)]">
            Ball #{entry.seq}
          </span>
          <Badge variant={isAi ? "upcoming" : "completed"}>{isAi ? "AI" : "Template"}</Badge>
          {isAi && entry.model && (
            <span className="text-[11px] text-[var(--kb-text-muted)] truncate max-w-[10rem]">
              {entry.model}
            </span>
          )}
        </div>
        {timeLabel && (
          <time
            dateTime={entry.updatedAt || entry.createdAt}
            className="kb-tabular text-[11px] text-[var(--kb-text-muted)] shrink-0"
          >
            {timeLabel}
          </time>
        )}
      </div>
      {/* Plain-text JSX interpolation only — never render commentary as HTML. */}
      <p className="text-[var(--kb-text-sm)] leading-relaxed text-[var(--kb-text-primary)]">
        {entry.text}
      </p>
    </article>
  );
}
