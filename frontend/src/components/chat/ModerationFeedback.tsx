import { AlertIcon, ClockIcon } from "../ui/Icons";

export type ChatFeedbackState =
  | { kind: "rejected"; message: string }
  | { kind: "rate_limited"; secondsRemaining: number }
  | { kind: "unavailable"; message: string }
  | { kind: "error"; message: string };

export interface ModerationFeedbackProps {
  feedback: ChatFeedbackState | null;
}

export function ModerationFeedback({ feedback }: ModerationFeedbackProps) {
  if (!feedback) return null;

  if (feedback.kind === "rate_limited") {
    return (
      <div
        role="alert"
        className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-warning)]"
      >
        <ClockIcon className="h-4 w-4 shrink-0 mt-0.5" />
        <span>
          Rate limit reached (5 messages / 10s). Please wait{" "}
          <strong className="kb-tabular font-semibold">{feedback.secondsRemaining}s</strong> before
          sending again.
        </span>
      </div>
    );
  }

  if (feedback.kind === "unavailable") {
    return (
      <div
        role="alert"
        className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-warning)]"
      >
        <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
        <span>{feedback.message} Your message was not published.</span>
      </div>
    );
  }

  if (feedback.kind === "rejected") {
    return (
      <div
        role="alert"
        className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
      >
        <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
        <span>{feedback.message} It was not published to the match chat.</span>
      </div>
    );
  }

  return (
    <div
      role="alert"
      className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
    >
      <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
      <span>{feedback.message}</span>
    </div>
  );
}
