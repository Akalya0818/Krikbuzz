import { cn } from "../../lib/cn";
import type { ChatMessageItem } from "../../types/engagement";

export interface ChatMessageProps {
  message: ChatMessageItem;
  isOwnMessage: boolean;
}

function formatMessageTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

export function ChatMessage({ message, isOwnMessage }: ChatMessageProps) {
  const formattedTime = formatMessageTime(message.createdAt);

  return (
    <article
      className={cn(
        "rounded-[var(--kb-radius-sm)] border px-3 py-2",
        isOwnMessage
          ? "border-[var(--kb-accent-primary)]/40 bg-[var(--kb-accent-primary-muted)]"
          : "border-[var(--kb-border)] bg-[var(--kb-bg-secondary)]",
      )}
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-[var(--kb-text-xs)] font-semibold text-[var(--kb-text-primary)] truncate">
          {message.name}
          {isOwnMessage && (
            <span className="ml-1.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--kb-accent-primary)]">
              You
            </span>
          )}
        </span>
        {formattedTime && (
          <time
            dateTime={message.createdAt}
            className="kb-tabular text-[11px] text-[var(--kb-text-muted)] shrink-0"
          >
            {formattedTime}
          </time>
        )}
      </div>
      {/* Plain-text JSX interpolation only — never render user chat as HTML. */}
      <p className="mt-1 whitespace-pre-wrap break-words text-[var(--kb-text-sm)] text-[var(--kb-text-secondary)]">
        {message.text}
      </p>
    </article>
  );
}
