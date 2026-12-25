import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, enhanceMatchCommentary, fetchMatchCommentary } from "../../lib/api";
import type { CommentaryEntry, CommentaryWsEvent } from "../../types/ai";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { IconButton } from "../ui/IconButton";
import { RefreshIcon, SignalIcon, SparklesIcon } from "../ui/Icons";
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
  const [enhancing, setEnhancing] = useState(false);
  const [enhanceNotice, setEnhanceNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(
    null,
  );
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
    setEnhanceNotice(null);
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

  const handleEnhance = useCallback(async () => {
    if (enhancing || counts.template === 0) return;
    setEnhancing(true);
    setEnhanceNotice(null);
    try {
      const res = await enhanceMatchCommentary(matchId);
      setEntries((prev) => mergeCommentary(prev, res.commentary));
      if (res.upgraded > 0) {
        setEnhanceNotice({
          kind: "ok",
          text: `Upgraded ${res.upgraded} recent ${res.upgraded === 1 ? "ball" : "balls"} with AI commentary.`,
        });
      } else {
        setEnhanceNotice({
          kind: "ok",
          text: "Recent deliveries are already enhanced or kept as instant lines.",
        });
      }
    } catch (err) {
      setEnhanceNotice({
        kind: "error",
        text:
          err instanceof ApiError
            ? err.message
            : "Could not enhance commentary right now.",
      });
    } finally {
      setEnhancing(false);
    }
  }, [enhancing, counts.template, matchId]);

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <SignalIcon className="h-5 w-5 text-[var(--kb-accent-secondary)] shrink-0" />
            <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)] truncate">
              Live Commentary
            </h3>
            {counts.ai > 0 ? (
              <Badge variant="upcoming">{counts.ai} AI</Badge>
            ) : entries.length > 0 ? (
              <Badge variant="completed">Instant</Badge>
            ) : null}
          </div>
          <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            Ball-by-ball updates in chronological order. Tap Enhance for on-demand AI lines.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {counts.template > 0 && (
            <Button
              variant="secondary"
              size="sm"
              loading={enhancing}
              onClick={() => void handleEnhance()}
            >
              <SparklesIcon className="h-3.5 w-3.5" />
              Enhance
            </Button>
          )}
          <IconButton
            label="Refresh commentary"
            onClick={() => void loadCommentary()}
            disabled={loading}
          >
            <RefreshIcon className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
          </IconButton>
        </div>
      </div>

      {enhanceNotice && (
        <p
          role={enhanceNotice.kind === "error" ? "alert" : "status"}
          className={
            enhanceNotice.kind === "ok"
              ? "rounded-[var(--kb-radius-sm)] border border-[var(--kb-success-border)] bg-[var(--kb-success-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-success)]"
              : "rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
          }
        >
          {enhanceNotice.text}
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
