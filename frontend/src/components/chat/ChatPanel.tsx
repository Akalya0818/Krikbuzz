import { useCallback, useEffect, useState } from "react";
import { ApiError, fetchChatHistory, postChatMessage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import type { ChatMessageItem } from "../../types/engagement";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import { RefreshIcon, SignalIcon } from "../ui/Icons";
import { IconButton } from "../ui/IconButton";
import { ChatComposer } from "./ChatComposer";
import { ChatMessageList } from "./ChatMessageList";
import type { ChatFeedbackState } from "./ModerationFeedback";

export interface ChatPanelProps {
  matchId: string;
  incomingMessages: ChatMessageItem[];
  onOpenAuth: () => void;
}

function mergeChronological(
  existing: ChatMessageItem[],
  additions: ChatMessageItem[],
): ChatMessageItem[] {
  const byId = new Map<string, ChatMessageItem>();
  for (const m of existing) byId.set(m.id, m);
  for (const m of additions) byId.set(m.id, m);
  return Array.from(byId.values()).sort((a, b) => {
    if (a.createdAt < b.createdAt) return -1;
    if (a.createdAt > b.createdAt) return 1;
    return a.id.localeCompare(b.id);
  });
}

export function ChatPanel({ matchId, incomingMessages, onOpenAuth }: ChatPanelProps) {
  const { token, user, handleUnauthorized } = useAuth();
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [feedback, setFeedback] = useState<ChatFeedbackState | null>(null);
  const [cooldownSeconds, setCooldownSeconds] = useState(0);

  const loadHistory = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchChatHistory(matchId, 50, signal);
        if (!signal?.aborted) {
          setMessages((prev) => mergeChronological(prev, res.messages));
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        setError(err instanceof ApiError ? err.message : "Unable to load chat history.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [matchId],
  );

  useEffect(() => {
    setMessages([]);
    const controller = new AbortController();
    void loadHistory(controller.signal);
    return () => controller.abort();
  }, [loadHistory]);

  // Merge live WebSocket chat events idempotently (deduped by message ID).
  useEffect(() => {
    if (incomingMessages.length === 0) return;
    setMessages((prev) => mergeChronological(prev, incomingMessages));
  }, [incomingMessages]);

  // Decrement active Retry-After rate-limit countdown every second.
  useEffect(() => {
    if (cooldownSeconds <= 0) return;
    const timer = window.setTimeout(() => {
      setCooldownSeconds((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [cooldownSeconds]);

  // Keep feedback banner synchronized with cooldown countdown.
  const activeFeedback: ChatFeedbackState | null =
    cooldownSeconds > 0
      ? { kind: "rate_limited", secondsRemaining: cooldownSeconds }
      : feedback?.kind === "rate_limited"
        ? null
        : feedback;

  const handleSend = useCallback(
    async (text: string): Promise<boolean> => {
      if (!token) {
        onOpenAuth();
        return false;
      }
      setSending(true);
      setFeedback(null);
      try {
        const created = await postChatMessage(matchId, text, token);
        setMessages((prev) => mergeChronological(prev, [created]));
        return true;
      } catch (err) {
        if (err instanceof ApiError) {
          if (err.status === 401) {
            handleUnauthorized();
            setFeedback({ kind: "error", message: "Your session expired. Please sign in again." });
          } else if (err.status === 429) {
            const wait = err.retryAfter ?? 10;
            setCooldownSeconds(wait);
            setFeedback({ kind: "rate_limited", secondsRemaining: wait });
          } else if (err.status === 422) {
            setFeedback({
              kind: "rejected",
              message: err.message || "Message rejected by moderation.",
            });
          } else if (err.status === 503) {
            setFeedback({
              kind: "unavailable",
              message: "AI moderation is temporarily unavailable.",
            });
          } else {
            setFeedback({
              kind: "error",
              message: `Could not send message: ${err.message}`,
            });
          }
        } else {
          setFeedback({
            kind: "error",
            message: "Network error while sending message. Please try again.",
          });
        }
        return false;
      } finally {
        setSending(false);
      }
    },
    [matchId, token, onOpenAuth, handleUnauthorized],
  );

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <SignalIcon className="h-5 w-5 text-[var(--kb-accent-secondary)] shrink-0" />
            <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)] whitespace-nowrap">
              Fan Chat
            </h3>
            <Badge variant="completed">AI Moderated</Badge>
          </div>
          <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            Live match conversation · fail-closed moderation protects the room.
          </p>
        </div>
        <IconButton
          label="Refresh chat history"
          onClick={() => void loadHistory()}
          disabled={loading}
          className="shrink-0"
        >
          <RefreshIcon className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
        </IconButton>
      </div>

      <ChatMessageList
        messages={messages}
        currentUserId={user?.id ?? null}
        loading={loading}
        error={error}
        onRetry={() => void loadHistory()}
      />

      <ChatComposer
        authenticated={Boolean(user && token)}
        sending={sending}
        cooldownSeconds={cooldownSeconds}
        feedback={activeFeedback}
        onSend={handleSend}
        onOpenAuth={onOpenAuth}
      />
    </Card>
  );
}
