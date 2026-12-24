import { useId, useState, type FormEvent } from "react";
import { Button } from "../ui/Button";
import { AlertIcon } from "../ui/Icons";

export const MAX_ASK_LENGTH = 300;

const SUGGESTIONS = [
  "What is the current score?",
  "Who is batting right now?",
  "What is the required run rate?",
];

export interface AskQuestionFormProps {
  loading: boolean;
  onAsk: (question: string) => Promise<void>;
}

export function AskQuestionForm({ loading, onAsk }: AskQuestionFormProps) {
  const [question, setQuestion] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const inputId = useId();

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (loading) return;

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
    await onAsk(trimmed);
  };

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-3" noValidate>
      <div className="flex flex-col gap-1.5">
        <label
          htmlFor={inputId}
          className="text-[var(--kb-text-xs)] font-medium text-[var(--kb-text-secondary)]"
        >
          Ask a question about this match
        </label>
        <input
          id={inputId}
          type="text"
          maxLength={MAX_ASK_LENGTH}
          value={question}
          onChange={(e) => {
            setQuestion(e.target.value);
            if (validationError) setValidationError(null);
          }}
          disabled={loading}
          placeholder="e.g. What is the target and required run rate?"
          className="min-h-11 w-full rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-secondary)] px-3 text-[var(--kb-text-sm)] text-[var(--kb-text-primary)] placeholder:text-[var(--kb-text-muted)] disabled:opacity-60"
        />
      </div>

      <div className="flex flex-wrap gap-1.5" aria-label="Example questions">
        {SUGGESTIONS.map((s) => (
          <button
            key={s}
            type="button"
            disabled={loading}
            onClick={() => {
              setQuestion(s);
              setValidationError(null);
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

      <div className="flex items-center justify-between gap-3">
        <span className="kb-tabular text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
          {question.length}/{MAX_ASK_LENGTH} · Grounded in live PostgreSQL data
        </span>
        <Button type="submit" variant="primary" size="sm" loading={loading} disabled={loading}>
          Ask
        </Button>
      </div>
    </form>
  );
}
