import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, fetchMatchCommentary } from "../../lib/api";
import type { CommentaryEntry, CommentaryWsEvent } from "../../types/ai";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import { IconButton } from "../ui/IconButton";
import { RefreshIcon, SignalIcon } from "../ui/Icons";
import { CommentaryTimeline } from "./CommentaryTimeline";

export interface AICommentaryPanelProps {
  matchId: string;
  incomingEvents: CommentaryWsEvent[];
}

function mergeCommentary(
  existing: CommentaryEntry[],
  additions: CommentaryEntry[],
): CommentaryEntry[] {
  const bySeq = new Map<number, CommentaryEntry>();
  for (const item of existing) {
    bySeq.set(item.seq, item);
  }
  for (const next of additions) {
    const prev = bySeq.get(next.seq);
    // Never downgrade a verified AI entry back to a template entry.
    if (prev && prev.source === "ai" && next.source !== "ai") {
      continue;
    }
    if (prev && prev.source === next.source && prev.text === next.text && prev.model === next.model) {
      continue;
    }
    bySeq.set(next.seq, next);
  }
  return Array.from(bySeq.values())
    .sort((a, b) => a.seq - b.seq)
    .slice(-100);
}

export function AICommentaryPanel({ matchId, incomingEvents }: AICommentaryPanelProps) {
  const [entries, setEntries] = useState<CommentaryEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadCommentary = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchMatchCommentary(matchId, 50, signal);
        if (!signal?.aborted) {
          setEntries((prev) => mergeCommentary(prev, res.commentary));
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        setError(err instanceof ApiError ? err.message : "Unable to load commentary.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [matchId],
  );

  useEffect(() => {
    setEntries([]);
    const controller = new AbortController();
    void loadCommentary(controller.signal);
    return () => controller.abort();
  }, [loadCommentary]);

  // Merge live WebSocket commentary events idempotently (by seq, never downgrading AI -> template).
  useEffect(() => {
    if (incomingEvents.length === 0) return;
    const mapped: CommentaryEntry[] = incomingEvents.map((ev) => ({
      seq: ev.seq,
      text: ev.text,
      source: ev.source,
      model: ev.model,
      createdAt: ev.createdAt,
      updatedAt: ev.createdAt,
    }));
    setEntries((prev) => mergeCommentary(prev, mapped));
  }, [incomingEvents]);

  const counts = useMemo(() => {
    let ai = 0;
    let template = 0;
    for (const e of entries) {
      if (e.source === "ai") ai += 1;
      else template += 1;
    }
    return { ai, template };
  }, [entries]);

  const isTemplateOnly = entries.length > 0 && counts.ai === 0;

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <SignalIcon className="h-5 w-5 text-[var(--kb-accent-secondary)] shrink-0" />
            <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)] truncate">
              AI Live Commentary
            </h3>
            {counts.ai > 0 ? (
              <Badge variant="upcoming">{counts.ai} AI</Badge>
            ) : isTemplateOnly ? (
              <Badge variant="warning">Template Only</Badge>
            ) : null}
          </div>
          <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            Grounded ball-by-ball lines ordered chronologically by ball sequence.
          </p>
        </div>
        <IconButton
          label="Refresh commentary"
          onClick={() => void loadCommentary()}
          disabled={loading}
          className="shrink-0"
        >
          <RefreshIcon className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
        </IconButton>
      </div>

      {isTemplateOnly && (
        <p className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-warning)]">
          Showing deterministic template commentary from the backend. AI-upgraded lines appear
          automatically when the backend commentary worker is active.
        </p>
      )}

      <CommentaryTimeline
        entries={entries}
        loading={loading}
        error={error}
        onRetry={() => void loadCommentary()}
      />
    </Card>
  );
}
