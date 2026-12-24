import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, askMatchQuestion } from "../../lib/api";
import type { AskResponse } from "../../types/ai";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import { AlertIcon, CheckCircleIcon } from "../ui/Icons";
import { AskAnswer } from "./AskAnswer";
import { AskQuestionForm } from "./AskQuestionForm";

export interface AskTheMatchPanelProps {
  matchId: string;
}

export function AskTheMatchPanel({ matchId }: AskTheMatchPanelProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<{ kind: "unavailable" | "error"; message: string } | null>(
    null,
  );
  const [lastResult, setLastResult] = useState<{ question: string; response: AskResponse } | null>(
    null,
  );

  const inFlightRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setLastResult(null);
    setError(null);
    return () => {
      abortRef.current?.abort();
    };
  }, [matchId]);

  const handleAsk = useCallback(
    async (question: string) => {
      if (inFlightRef.current) return;
      inFlightRef.current = true;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setLoading(true);
      setError(null);

      try {
        const res = await askMatchQuestion(matchId, question, controller.signal);
        if (!controller.signal.aborted) {
          setLastResult({ question, response: res });
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        if (err instanceof ApiError) {
          if (err.status === 503) {
            setError({
              kind: "unavailable",
              message:
                "Ask the Match AI provider is temporarily unavailable. No answer was fabricated.",
            });
          } else if (err.status === 422) {
            setError({ kind: "error", message: err.message || "Invalid question." });
          } else if (err.status === 404) {
            setError({ kind: "error", message: "Match not found." });
          } else if (err.status === 429) {
            setError({
              kind: "unavailable",
              message: "Too many questions right now. Please try again shortly.",
            });
          } else {
            setError({ kind: "error", message: `Unable to answer right now: ${err.message}` });
          }
        } else {
          setError({
            kind: "error",
            message: "Network error while asking the match. Please try again.",
          });
        }
      } finally {
        inFlightRef.current = false;
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [matchId],
  );

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <CheckCircleIcon className="h-5 w-5 text-[var(--kb-accent-primary)] shrink-0" />
            <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)]">
              Ask the Match
            </h3>
            <Badge variant="upcoming">Grounded AI</Badge>
          </div>
          <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            Every factual answer is verified against authoritative PostgreSQL data for match{" "}
            <span className="kb-tabular font-medium text-[var(--kb-text-secondary)]">
              {matchId}
            </span>
            .
          </p>
        </div>
      </div>

      <AskQuestionForm matchId={matchId} loading={loading} onAsk={handleAsk} />

      {error && (
        <div
          role="alert"
          aria-live="assertive"
          className={
            error.kind === "unavailable"
              ? "flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] px-3.5 py-2.5 text-[var(--kb-text-xs)] text-[var(--kb-warning)]"
              : "flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3.5 py-2.5 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
          }
        >
          <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{error.message}</span>
        </div>
      )}

      {lastResult && (
        <AskAnswer
          matchId={matchId}
          question={lastResult.question}
          response={lastResult.response}
        />
      )}
    </Card>
  );
}
