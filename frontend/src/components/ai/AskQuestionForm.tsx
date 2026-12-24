import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { useSpeechRecognition } from "../../hooks/useSpeechRecognition";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { AlertIcon, SignalIcon } from "../ui/Icons";

export const MAX_ASK_LENGTH = 300;

const SUGGESTIONS = [
  "What is the current score?",
  "Who is batting right now?",
  "What is the required run rate?",
];

export interface AskQuestionFormProps {
  matchId?: string;
  loading: boolean;
  onAsk: (question: string) => Promise<void>;
}

export function AskQuestionForm({ matchId, loading, onAsk }: AskQuestionFormProps) {
  const [question, setQuestion] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [truncationNotice, setTruncationNotice] = useState<string | null>(null);
  const inputId = useId();

  const handleFinalTranscript = useCallback((transcript: string, wasTruncated: boolean) => {
    setQuestion(transcript);
    setValidationError(null);
    setTruncationNotice(
      wasTruncated
        ? `Transcript was trimmed to ${MAX_ASK_LENGTH} characters. Review or edit before submitting.`
        : null,
    );
  }, []);

  const speech = useSpeechRecognition({
    maxLength: MAX_ASK_LENGTH,
    onFinalTranscript: handleFinalTranscript,
  });

  // Always stop listening and clear transient notices when switching matches.
  useEffect(() => {
    speech.reset();
    setTruncationNotice(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matchId]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (loading) return;

    // Never submit while microphone is still actively capturing interim audio.
    if (speech.state === "listening") {
      speech.stop();
    }

    const trimmed = question.trim();
    if (!trimmed) {
      setValidationError("Please enter a question about this match.");
      return;
    }
    if (trimmed.length > MAX_ASK_LENGTH) {
      setValidationError(`Question must be at most ${MAX_ASK_LENGTH} characters.`);
      return;
    }

    setValidationError(null);
    setTruncationNotice(null);
    await onAsk(trimmed);
  };

  const isListening = speech.state === "listening";

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-3" noValidate>
      <div className="flex flex-col gap-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label
            htmlFor={inputId}
            className="text-[var(--kb-text-xs)] font-medium text-[var(--kb-text-secondary)]"
          >
            Ask a question about this match
          </label>
          {isListening && (
            <Badge variant="live" icon={<SignalIcon className="h-3.5 w-3.5" />}>
              Listening
            </Badge>
          )}
        </div>
        <input
          id={inputId}
          type="text"
          maxLength={MAX_ASK_LENGTH}
          value={question}
          onChange={(e) => {
            setQuestion(e.target.value);
            if (validationError) setValidationError(null);
            if (truncationNotice) setTruncationNotice(null);
          }}
          disabled={loading}
          placeholder="e.g. What is the target and required run rate?"
          className="min-h-11 w-full rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-secondary)] px-3 text-[var(--kb-text-sm)] text-[var(--kb-text-primary)] placeholder:text-[var(--kb-text-muted)] disabled:opacity-60"
        />
      </div>

      {/* Live-region status updates for voice recognition without auto-submitting. */}
      <div role="status" aria-live="polite" className="empty:hidden flex flex-col gap-1.5">
        {isListening && (
          <p className="text-[var(--kb-text-xs)] text-[var(--kb-accent-secondary)]">
            {speech.interimTranscript
              ? `Interim transcript: "${speech.interimTranscript}"`
              : "Listening for your question... Speak clearly, then review before submitting."}
          </p>
        )}
        {speech.state === "transcript_ready" && !isListening && (
          <div className="flex flex-wrap items-center justify-between gap-2 text-[var(--kb-text-xs)] text-[var(--kb-success)]">
            <span>Transcript ready — edit if needed, then press Ask.</span>
            <button
              type="button"
              onClick={() => {
                setQuestion("");
                setTruncationNotice(null);
                speech.reset();
              }}
              className="underline hover:text-[var(--kb-text-primary)] cursor-pointer"
            >
              Discard transcript
            </button>
          </div>
        )}
        {truncationNotice && (
          <p className="text-[var(--kb-text-xs)] text-[var(--kb-warning)]">{truncationNotice}</p>
        )}
        {speech.state === "unsupported" && (
          <p className="text-[11px] text-[var(--kb-text-muted)]">
            Voice input is not supported in this browser. Text entry remains available.
          </p>
        )}
      </div>

      {speech.errorMessage && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-warning)]"
        >
          <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{speech.errorMessage}</span>
        </div>
      )}

      <div className="flex flex-wrap gap-1.5" aria-label="Example questions">
        {SUGGESTIONS.map((s) => (
          <button
            key={s}
            type="button"
            disabled={loading}
            onClick={() => {
              setQuestion(s);
              setValidationError(null);
              setTruncationNotice(null);
            }}
            className="rounded-[var(--kb-radius-pill)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-2.5 py-1 text-[11px] text-[var(--kb-text-secondary)] hover:border-[var(--kb-border-strong)] hover:text-[var(--kb-text-primary)] cursor-pointer disabled:opacity-50"
          >
            {s}
          </button>
        ))}
      </div>

      {validationError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
        >
          <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{validationError}</span>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="kb-tabular text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
          {question.length}/{MAX_ASK_LENGTH} · Grounded in live PostgreSQL data
        </span>
        <div className="flex items-center gap-2">
          {speech.supported && (
            <Button
              type="button"
              variant={isListening ? "outline" : "secondary"}
              size="sm"
              disabled={loading}
              aria-pressed={isListening}
              aria-label={isListening ? "Stop voice input" : "Ask by voice"}
              onClick={() => (isListening ? speech.stop() : speech.start())}
              className="whitespace-nowrap"
            >
              <SignalIcon className="h-3.5 w-3.5" />
              {isListening ? "Stop Mic" : "Voice"}
            </Button>
          )}
          <Button type="submit" variant="primary" size="sm" loading={loading} disabled={loading}>
            Ask
          </Button>
        </div>
      </div>

      {speech.supported && (
        <p className="text-[11px] text-[var(--kb-text-muted)]">
          Privacy note: microphone activates only when you click Voice. Browser speech recognition
          may use remote services depending on your browser; KrikBuzz Live does not record or store
          audio or transcripts.
        </p>
      )}
    </form>
  );
}
