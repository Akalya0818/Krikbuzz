import { useCallback, useEffect, useState } from "react";
import { ApiError, fetchMatchSummaries, generateInningsSummary } from "../../lib/api";
import type { InningsSummaryResponse } from "../../types/ai";
import type { InningsDetail } from "../../types/match";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { ErrorState } from "../ui/ErrorState";
import { AlertIcon, ClockIcon, RefreshIcon, TrophyIcon } from "../ui/Icons";
import { IconButton } from "../ui/IconButton";
import { LoadingIndicator } from "../ui/LoadingIndicator";
import { InningsSummaryCard } from "./InningsSummaryCard";

export interface InningsSummaryPanelProps {
  matchId: string;
  cycle: number | null;
  innings: InningsDetail[];
}

export function InningsSummaryPanel({ matchId, cycle, innings }: InningsSummaryPanelProps) {
  const [summaries, setSummaries] = useState<InningsSummaryResponse[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generatingFor, setGeneratingFor] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const loadSummaries = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchMatchSummaries(matchId, signal);
        if (!signal?.aborted) {
          setSummaries(res.summaries);
          setSelectedId((prev) => {
            if (prev && res.summaries.some((s) => s.inningsId === prev)) return prev;
            return res.summaries[0]?.inningsId ?? null;
          });
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        setError(err instanceof ApiError ? err.message : "Unable to load innings summaries.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [matchId],
  );

  useEffect(() => {
    setSummaries([]);
    setSelectedId(null);
    setActionError(null);
    const controller = new AbortController();
    void loadSummaries(controller.signal);
    return () => controller.abort();
  }, [loadSummaries]);

  const handleGenerate = useCallback(
    async (inningsNo: 1 | 2) => {
      setGeneratingFor(inningsNo);
      setActionError(null);
      try {
        const created = await generateInningsSummary(matchId, inningsNo, cycle ?? undefined);
        setSummaries((prev) => {
          const rest = prev.filter((s) => s.inningsId !== created.inningsId);
          return [created, ...rest];
        });
        setSelectedId(created.inningsId);
      } catch (err) {
        if (err instanceof ApiError) {
          setActionError(err.message);
        } else {
          setActionError("Network error while requesting innings summary.");
        }
      } finally {
        setGeneratingFor(null);
      }
    },
    [matchId, cycle],
  );

  const completedInnings = innings.filter(
    (inn) => inn.status === "completed" && (inn.inningsNo === 1 || inn.inningsNo === 2),
  );
  const selectedSummary = summaries.find((s) => s.inningsId === selectedId) ?? summaries[0] ?? null;

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <TrophyIcon className="h-5 w-5 text-[var(--kb-accent-primary)] shrink-0" />
            <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)] truncate">
              AI Innings Summary
            </h3>
          </div>
          <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            Grounded 3-highlight recaps persisted for completed innings (zero auto LLM calls on
            load).
          </p>
        </div>
        <IconButton
          label="Refresh innings summaries"
          onClick={() => void loadSummaries()}
          disabled={loading}
          className="shrink-0"
        >
          <RefreshIcon className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
        </IconButton>
      </div>

      {completedInnings.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {completedInnings.map((inn) => {
            const innNo = inn.inningsNo as 1 | 2;
            const existsForCurrentCycle =
              cycle !== null && summaries.some((s) => s.cycle === cycle && s.inningsNo === innNo);
            if (existsForCurrentCycle) return null;
            return (
              <Button
                key={`gen-${innNo}`}
                variant="secondary"
                size="sm"
                loading={generatingFor === innNo}
                disabled={generatingFor !== null}
                onClick={() => void handleGenerate(innNo)}
              >
                Generate Inn {innNo} Summary
              </Button>
            );
          })}
        </div>
      )}

      {actionError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
        >
          <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{actionError}</span>
        </div>
      )}

      {loading && summaries.length === 0 ? (
        <div className="py-10 flex justify-center">
          <LoadingIndicator label="Loading innings summaries..." />
        </div>
      ) : error && summaries.length === 0 ? (
        <ErrorState
          title="Summaries unavailable"
          description={error}
          onRetry={() => void loadSummaries()}
        />
      ) : summaries.length === 0 ? (
        <EmptyState
          icon={<ClockIcon className="h-5 w-5" />}
          title="No innings summaries yet"
          description={
            completedInnings.length > 0
              ? "Select a completed innings above to generate its grounded 3-highlight summary."
              : "Innings summaries become available once an innings completes."
          }
        />
      ) : (
        <>
          {summaries.length > 1 && (
            <div
              role="tablist"
              aria-label="Innings summaries"
              className="flex flex-wrap gap-1.5 border-b border-[var(--kb-border)] pb-2.5"
            >
              {summaries.map((s) => {
                const active = selectedSummary?.inningsId === s.inningsId;
                return (
                  <button
                    key={s.inningsId}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setSelectedId(s.inningsId)}
                    className={
                      active
                        ? "min-h-9 rounded-[var(--kb-radius-sm)] border border-[var(--kb-accent-primary)] bg-[var(--kb-accent-primary-muted)] px-3 kb-tabular text-[var(--kb-text-xs)] font-semibold text-[var(--kb-text-primary)] cursor-pointer"
                        : "min-h-9 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 kb-tabular text-[var(--kb-text-xs)] font-medium text-[var(--kb-text-secondary)] hover:border-[var(--kb-border-strong)] cursor-pointer"
                    }
                  >
                    Cycle {s.cycle} · Inn {s.inningsNo}
                  </button>
                );
              })}
            </div>
          )}

          {selectedSummary && <InningsSummaryCard summary={selectedSummary} />}
        </>
      )}
    </Card>
  );
}
