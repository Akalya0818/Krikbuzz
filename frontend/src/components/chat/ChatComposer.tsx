import { useId, useState, type FormEvent, type KeyboardEvent } from "react";
import { Button } from "../ui/Button";
import { ModerationFeedback, type ChatFeedbackState } from "./ModerationFeedback";

export const MAX_CHAT_LENGTH = 500;

export interface ChatComposerProps {
  authenticated: boolean;
  sending: boolean;
  cooldownSeconds: number;
  feedback: ChatFeedbackState | null;
  onSend: (text: string) => Promise<boolean>;
  onOpenAuth: () => void;
}

export function ChatComposer({
  authenticated,
  sending,
  cooldownSeconds,
  feedback,
  onSend,
  onOpenAuth,
}: ChatComposerProps) {
  const [draft, setDraft] = useState("");
  const inputId = useId();

  if (!authenticated) {
    return (
      <div className="flex flex-col items-start justify-between gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] p-3.5 sm:flex-row sm:items-center">
        <p className="text-[var(--kb-text-xs)] text-[var(--kb-text-secondary)]">
          Sign in to post moderated messages in live fan chat.
        </p>
        <Button variant="primary" size="sm" onClick={onOpenAuth} className="whitespace-nowrap shrink-0">
          Sign in to chat
        </Button>
      </div>
    );
  }

  const trimmed = draft.trim();
  const isDisabled = sending || cooldownSeconds > 0;
  const canSubmit = !isDisabled && trimmed.length >= 1 && draft.length <= MAX_CHAT_LENGTH;

  const submitCurrent = async () => {
    if (!canSubmit) return;
    const ok = await onSend(trimmed);
    if (ok) {
      setDraft("");
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void submitCurrent();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void submitCurrent();
    }
  };

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-2.5">
      <ModerationFeedback feedback={feedback} />

      <div className="flex flex-col gap-1.5">
        <label htmlFor={inputId} className="sr-only">
          Fan chat message
        </label>
        <textarea
          id={inputId}
          rows={2}
          maxLength={MAX_CHAT_LENGTH}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isDisabled}
          placeholder="Share a reaction to the match (Enter to send, Shift+Enter for newline)..."
          className="w-full resize-none rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-secondary)] px-3 py-2 text-[var(--kb-text-sm)] text-[var(--kb-text-primary)] placeholder:text-[var(--kb-text-muted)] disabled:opacity-60"
        />
      </div>

      <div className="flex items-center justify-between gap-3">
        <span className="kb-tabular text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
          {draft.length}/{MAX_CHAT_LENGTH} · Moderated · 5 msgs / 10s
        </span>
        <Button type="submit" variant="primary" size="sm" loading={sending} disabled={!canSubmit}>
          {cooldownSeconds > 0 ? `Wait ${cooldownSeconds}s` : "Send"}
        </Button>
      </div>
    </form>
  );
}
