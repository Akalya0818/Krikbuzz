import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { ApiError, fetchMyPredictions, submitPrediction } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import type { PredictionBucket, PredictionItem } from "../../types/engagement";
import type { MatchDetailResponse } from "../../types/match";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { AlertIcon, CheckCircleIcon, TrophyIcon } from "../ui/Icons";
import { LoadingIndicator } from "../ui/LoadingIndicator";
import { PredictionOption } from "./PredictionOption";
import { PredictionResult } from "./PredictionResult";

export interface PredictionCardProps {
  match: MatchDetailResponse;
  refreshTrigger: number;
  onOpenAuth: () => void;
  onPredictionSaved?: () => void;
}

const BUCKETS: ReadonlyArray<PredictionBucket> = ["0-5", "6-10", "11+"];

export function PredictionCard({
  match,
  refreshTrigger,
  onOpenAuth,
  onPredictionSaved,
}: PredictionCardProps) {
  const { token, user, handleUnauthorized } = useAuth();
  const [selectedOver, setSelectedOver] = useState<number | null>(null);
  const [selectedBucket, setSelectedBucket] = useState<PredictionBucket | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(
    null,
  );

  const [predictions, setPredictions] = useState<PredictionItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const activeInnings = useMemo(() => {
    if (match.activeInningsNo === null) return null;
    return (
      match.innings.find(
        (inn) => inn.inningsNo === match.activeInningsNo && inn.status === "in_progress",
      ) ?? null
    );
  }, [match.activeInningsNo, match.innings]);

  // Any committed delivery in an over (including wide/no-ball) locks predictions for that over.
  const upcomingOvers = useMemo(() => {
    if (!activeInnings || match.cycle === null) return [] as number[];
    const maxStartedFromLegal = Math.ceil(activeInnings.legalDeliveries / 6);
    const maxStartedFromEvents = activeInnings.currentOverDeliveries.reduce(
      (max, d) => (d.cycle === match.cycle && d.innings === activeInnings.inningsNo ? Math.max(max, d.over) : max),
      0,
    );
    const firstUpcoming = Math.max(maxStartedFromLegal, maxStartedFromEvents) + 1;
    const list: number[] = [];
    for (let o = firstUpcoming; o <= match.oversPerInnings; o += 1) {
      list.push(o);
    }
    return list;
  }, [activeInnings, match.cycle, match.oversPerInnings]);

  // Keep selected over valid as overs begin.
  useEffect(() => {
    if (upcomingOvers.length === 0) {
      setSelectedOver(null);
      return;
    }
    setSelectedOver((prev) => (prev !== null && upcomingOvers.includes(prev) ? prev : upcomingOvers[0]));
  }, [upcomingOvers]);

  const loadMyPredictions = useCallback(
    async (signal?: AbortSignal) => {
      if (!token) {
        setPredictions([]);
        setHistoryError(null);
        return;
      }
      setHistoryLoading(true);
      setHistoryError(null);
      try {
        const res = await fetchMyPredictions(match.id, token, signal);
        if (!signal?.aborted) {
          setPredictions(res.predictions);
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        if (err instanceof ApiError && err.status === 401) {
          handleUnauthorized();
          setHistoryError("Your session expired. Please sign in again.");
        } else {
          setHistoryError(
            err instanceof ApiError ? err.message : "Failed to load your predictions.",
          );
        }
      } finally {
        if (!signal?.aborted) setHistoryLoading(false);
      }
    },
    [match.id, token, handleUnauthorized],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadMyPredictions(controller.signal);
    return () => controller.abort();
  }, [loadMyPredictions, refreshTrigger]);

  const existingForSelected = useMemo(() => {
    if (match.cycle === null || !activeInnings || selectedOver === null) return null;
    return (
      predictions.find(
        (p) =>
          p.cycle === match.cycle &&
          p.innings === activeInnings.inningsNo &&
          p.over === selectedOver,
      ) ?? null
    );
  }, [predictions, match.cycle, activeInnings, selectedOver]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFeedback(null);

    if (!token) {
      onOpenAuth();
      return;
    }
    if (match.cycle === null || !activeInnings || selectedOver === null) {
      setFeedback({ kind: "error", text: "No upcoming over is currently open for predictions." });
      return;
    }
    if (!selectedBucket) {
      setFeedback({ kind: "error", text: "Select a runs bucket before submitting." });
      return;
    }
    const inningsNo = activeInnings.inningsNo;
    if (inningsNo !== 1 && inningsNo !== 2) {
      setFeedback({ kind: "error", text: "Predictions are supported for innings 1 and 2 only." });
      return;
    }

    setSubmitting(true);
    try {
      const saved = await submitPrediction(
        match.id,
        {
          innings: inningsNo,
          over: selectedOver,
          bucket: selectedBucket,
          cycle: match.cycle,
        },
        token,
      );
      setFeedback({
        kind: "success",
        text: `Prediction saved: Over ${saved.over} (Inn ${saved.innings}, Cycle ${saved.cycle}) — ${saved.bucket} runs.`,
      });
      setSelectedBucket(null);
      setPredictions((prev) => [saved, ...prev.filter((p) => p.id !== saved.id)]);
      onPredictionSaved?.();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          handleUnauthorized();
          setFeedback({ kind: "error", text: "Please sign in again to submit a prediction." });
        } else if (err.status === 409) {
          setFeedback({ kind: "error", text: err.message });
        } else if (err.status === 422) {
          setFeedback({ kind: "error", text: err.message });
        } else {
          setFeedback({ kind: "error", text: `Unable to save prediction: ${err.message}` });
        }
      } else {
        setFeedback({ kind: "error", text: "Network error while submitting prediction." });
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Card className="flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <TrophyIcon className="h-5 w-5 text-[var(--kb-accent-primary)]" />
            <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)]">
              Over Runs Prediction
            </h3>
          </div>
          <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            Predict total runs in an upcoming over. Exact: 10 pts · Adjacent: 3 pts · Miss: 0 pts.
          </p>
        </div>
        {match.cycle !== null && activeInnings && (
          <Badge variant="upcoming">
            Cycle {match.cycle} · Inn {activeInnings.inningsNo}
          </Badge>
        )}
      </div>

      {!user ? (
        <div className="flex flex-col items-start justify-between gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] p-4 sm:flex-row sm:items-center">
          <p className="text-[var(--kb-text-sm)] text-[var(--kb-text-secondary)]">
            Sign in with a fan account to lock in over predictions and earn leaderboard points.
          </p>
          <Button variant="primary" size="sm" onClick={onOpenAuth} className="whitespace-nowrap shrink-0">
            Sign in to predict
          </Button>
        </div>
      ) : !activeInnings || match.cycle === null || upcomingOvers.length === 0 ? (
        <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] p-4 text-[var(--kb-text-sm)] text-[var(--kb-text-muted)]">
          No upcoming over is open for predictions right now. Next window opens at the start of the
          next innings or match cycle.
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-2">
            <span className="text-[var(--kb-text-xs)] font-medium uppercase tracking-wider text-[var(--kb-text-muted)]">
              Select Upcoming Over
            </span>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Upcoming overs">
              {upcomingOvers.map((overNo) => {
                const isSelected = selectedOver === overNo;
                const alreadyPicked = predictions.some(
                  (p) =>
                    p.cycle === match.cycle &&
                    p.innings === activeInnings.inningsNo &&
                    p.over === overNo,
                );
                return (
                  <button
                    key={overNo}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => {
                      setSelectedOver(overNo);
                      setFeedback(null);
                    }}
                    className={
                      isSelected
                        ? "min-h-10 rounded-[var(--kb-radius-sm)] border border-[var(--kb-accent-primary)] bg-[var(--kb-accent-primary-muted)] px-3.5 kb-tabular text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)] cursor-pointer"
                        : "min-h-10 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3.5 kb-tabular text-[var(--kb-text-sm)] font-medium text-[var(--kb-text-secondary)] hover:border-[var(--kb-border-strong)] cursor-pointer"
                    }
                  >
                    Over {overNo}
                    {alreadyPicked ? " ✓" : ""}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <span className="text-[var(--kb-text-xs)] font-medium uppercase tracking-wider text-[var(--kb-text-muted)]">
              Runs Bucket {selectedOver !== null ? `for Over ${selectedOver}` : ""}
            </span>
            <div
              role="radiogroup"
              aria-label="Predicted runs bucket"
              className="grid grid-cols-1 gap-2.5 sm:grid-cols-3"
            >
              {BUCKETS.map((bucket) => (
                <PredictionOption
                  key={bucket}
                  bucket={bucket}
                  selected={selectedBucket === bucket}
                  disabled={submitting || existingForSelected !== null}
                  onSelect={(b) => {
                    setSelectedBucket(b);
                    setFeedback(null);
                  }}
                />
              ))}
            </div>
          </div>

          {existingForSelected && (
            <p className="text-[var(--kb-text-xs)] text-[var(--kb-accent-secondary)]">
              You already submitted <strong className="font-semibold">{existingForSelected.bucket}</strong>{" "}
              for Cycle {existingForSelected.cycle}, Inn {existingForSelected.innings}, Over{" "}
              {existingForSelected.over}. Select another upcoming over to add a new pick.
            </p>
          )}

          {feedback && (
            <div
              role={feedback.kind === "error" ? "alert" : "status"}
              className={
                feedback.kind === "success"
                  ? "flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-success-border)] bg-[var(--kb-success-bg)] px-3 py-2.5 text-[var(--kb-text-xs)] text-[var(--kb-success)]"
                  : "flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3 py-2.5 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
              }
            >
              {feedback.kind === "success" ? (
                <CheckCircleIcon className="h-4 w-4 shrink-0 mt-0.5" />
              ) : (
                <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
              )}
              <span>{feedback.text}</span>
            </div>
          )}

          <div className="flex items-center justify-between gap-3 pt-1">
            <span className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
              Locks immediately when the first ball (incl. wide/no-ball) of that over commits.
            </span>
            <Button
              type="submit"
              variant="primary"
              loading={submitting}
              disabled={!selectedBucket || selectedOver === null || existingForSelected !== null}
            >
              Lock Prediction
            </Button>
          </div>
        </form>
      )}

      {user && (
        <div className="flex flex-col gap-2.5 border-t border-[var(--kb-border)] pt-4">
          <div className="flex items-center justify-between">
            <h4 className="text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
              Your Predictions
            </h4>
            <span className="kb-tabular text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
              {predictions.length} total
            </span>
          </div>

          {historyLoading && predictions.length === 0 ? (
            <LoadingIndicator label="Loading your predictions..." />
          ) : historyError ? (
            <p role="alert" className="text-[var(--kb-text-xs)] text-[var(--kb-error)]">
              {historyError}
            </p>
          ) : predictions.length === 0 ? (
            <p className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
              No predictions submitted for this match yet.
            </p>
          ) : (
            <div className="flex flex-col gap-2 max-h-64 overflow-y-auto pr-1">
              {predictions.slice(0, 20).map((pred) => (
                <PredictionResult key={pred.id} prediction={pred} />
              ))}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
