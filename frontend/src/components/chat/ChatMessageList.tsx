import { useEffect, useRef } from "react";
import type { ChatMessageItem } from "../../types/engagement";
import { EmptyState } from "../ui/EmptyState";
import { ErrorState } from "../ui/ErrorState";
import { SignalIcon } from "../ui/Icons";
import { LoadingIndicator } from "../ui/LoadingIndicator";
import { ChatMessage } from "./ChatMessage";

export interface ChatMessageListProps {
  messages: ChatMessageItem[];
  currentUserId: string | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

export function ChatMessageList({
  messages,
  currentUserId,
  loading,
  error,
  onRetry,
}: ChatMessageListProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [messages.length]);

  if (loading && messages.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)]">
        <LoadingIndicator label="Loading fan chat..." />
      </div>
    );
  }

  if (error && messages.length === 0) {
    return <ErrorState title="Chat history unavailable" description={error} onRetry={onRetry} />;
  }

  if (messages.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center">
        <EmptyState
          icon={<SignalIcon className="h-5 w-5" />}
          title="No messages yet"
          description="Be the first fan to react to the match."
        />
      </div>
    );
  }

  return (
    <div
      role="log"
      aria-live="polite"
      aria-label="Fan chat messages"
      className="flex h-72 flex-col gap-2 overflow-y-auto rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-primary)]/40 p-2.5"
    >
      {messages.map((msg) => (
        <ChatMessage
          key={msg.id}
          message={msg}
          isOwnMessage={currentUserId !== null && msg.userId === currentUserId}
        />
      ))}
      <div ref={bottomRef} aria-hidden="true" />
    </div>
  );
}
