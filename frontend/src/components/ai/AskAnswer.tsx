import { useEffect } from "react";
import { useSpeechSynthesis } from "../../hooks/useSpeechSynthesis";
import type { AskResponse } from "../../types/ai";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { AlertIcon, CheckCircleIcon } from "../ui/Icons";

export interface AskAnswerProps {
  matchId?: string;
  question: string;
  response: AskResponse;
}

function readEvidenceRows(evidence: Record<string, unknown>): Array<{ label: string; value: string }> {
  const rows: Array<{ label: string; value: string }> = [];
  const inn = evidence.currentInnings;
  if (typeof inn === "object" && inn !== null) {
    const obj = inn as Record<string, unknown>;
    if (typeof obj.battingTeam === "string" && typeof obj.runs === "number" && typeof obj.wickets === "number") {
      rows.push({ label: "Score", value: `${obj.battingTeam} ${obj.runs}/${obj.wickets}` });
    }
    if (typeof obj.overs === "string") {
      rows.push({ label: "Overs", value: obj.overs });
    }
    if (typeof obj.runRate === "number") {
      rows.push({ label: "Run Rate", value: String(obj.runRate) });
    }
    if (typeof obj.target === "number") {
      rows.push({ label: "Target", value: String(obj.target) });
    }
    if (typeof obj.requiredRunRate === "number") {
      rows.push({ label: "Required RR", value: String(obj.requiredRunRate) });
    }
  }
  const matchStatus = evidence.status;
  if (typeof matchStatus === "string" && rows.length === 0) {
    rows.push({ label: "Status", value: matchStatus });
  }
  if (typeof evidence.inningsNo === "number") {
    rows.push({ label: "Innings", value: String(evidence.inningsNo) });
  }
  if (typeof evidence.score === "string") {
    rows.push({ label: "Score", value: evidence.score });
  }
  if (typeof evidence.overs === "string") {
    rows.push({ label: "Overs", value: evidence.overs });
  }
  if (typeof evidence.target === "number") {
    rows.push({ label: "Target", value: String(evidence.target) });
  }
  if (typeof evidence.requiredRunRate === "number") {
    rows.push({ label: "Required RR", value: String(evidence.requiredRunRate) });
  }
  return rows.slice(0, 6);
}

export function AskAnswer({ matchId, question, response }: AskAnswerProps) {
  const evidenceRows = readEvidenceRows(response.evidence);
  const tts = useSpeechSynthesis();
  const canSpeak = tts.supported && response.verified && response.supported;

  // Cancel any active playback when match or returned answer changes.
  useEffect(() => {
    tts.stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matchId, response.answer]);

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-col gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-secondary)] p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)] truncate">
          Q: {question}
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          {!response.supported ? (
            <Badge variant="warning" icon={<AlertIcon className="h-3.5 w-3.5" />}>
              Unavailable
            </Badge>
          ) : response.verified ? (
            <Badge variant="success" icon={<CheckCircleIcon className="h-3.5 w-3.5" />}>
              Verified
            </Badge>
          ) : (
            <Badge variant="warning" icon={<AlertIcon className="h-3.5 w-3.5" />}>
              Unverified
            </Badge>
          )}
        </div>
      </div>

      {/* Plain-text JSX interpolation only — never render LLM output as HTML. */}
      <p className="text-[var(--kb-text-sm)] leading-relaxed text-[var(--kb-text-primary)] whitespace-pre-wrap">
        {response.answer}
      </p>

      {canSpeak && (
        <div className="flex flex-wrap items-center gap-2">
          {tts.speaking ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={tts.stop}
              aria-label="Stop reading answer"
            >
              Stop Speech
            </Button>
          ) : (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => tts.speak(response.answer)}
              aria-label="Read answer aloud"
            >
              Read Answer Aloud
            </Button>
          )}
        </div>
      )}

      {evidenceRows.length > 0 && (
        <div className="flex flex-wrap gap-2 border-t border-[var(--kb-border)] pt-3">
          {evidenceRows.map((row) => (
            <span
              key={row.label}
              className="rounded-[var(--kb-radius-pill)] border border-[var(--kb-border)] bg-[var(--kb-surface)] px-2.5 py-0.5 kb-tabular text-[11px] text-[var(--kb-text-secondary)]"
            >
              <span className="text-[var(--kb-text-muted)]">{row.label}:</span> {row.value}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
