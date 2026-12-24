import { useEffect, useRef } from "react";
import type { CommentaryEntry } from "../../types/ai";
import { EmptyState } from "../ui/EmptyState";
import { ErrorState } from "../ui/ErrorState";
import { ClockIcon } from "../ui/Icons";
import { LoadingIndicator } from "../ui/LoadingIndicator";
import { CommentaryItem } from "./CommentaryItem";

export interface CommentaryTimelineProps {
  entries: CommentaryEntry[];
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

export function CommentaryTimeline({
  entries,
  loading,
  error,
  onRetry,
}: CommentaryTimelineProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [entries.length]);

  if (loading && entries.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)]">
        <LoadingIndicator label="Loading ball commentary..." />
      </div>
    );
  }

  if (error && entries.length === 0) {
    return <ErrorState title="Commentary unavailable" description={error} onRetry={onRetry} />;
  }

  if (entries.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center">
        <EmptyState
          icon={<ClockIcon className="h-5 w-5" />}
          title="No commentary yet"
          description="Commentary entries appear here once deliveries are processed by the backend."
        />
      </div>
    );
  }

  return (
    <div
      role="log"
      aria-live="polite"
      aria-label="Ball commentary timeline"
      className="flex h-80 flex-col gap-2 overflow-y-auto rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-primary)]/40 p-2.5"
    >
      {entries.map((entry) => (
        <CommentaryItem key={entry.seq} entry={entry} />
      ))}
      <div ref={bottomRef} aria-hidden="true" />
    </div>
  );
}
