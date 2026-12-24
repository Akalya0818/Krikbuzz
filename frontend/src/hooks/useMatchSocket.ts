import { useCallback, useEffect, useRef, useState } from "react";
import { isValidBallEvent } from "../lib/api";
import { clientEnv } from "../lib/env";
import type { CommentaryWsEvent } from "../types/ai";
import type {
  ChatMessageItem,
  LeaderboardWsEvent,
  PredictionSettledEvent,
} from "../types/engagement";
import type { BallEvent, WsConnectionState } from "../types/match";

export interface UseMatchSocketOptions {
  matchId: string;
  initialSeq: number | null;
  enabled: boolean;
  onBallEvent: (event: BallEvent) => void;
  onGapDetected: (expectedSeq: number, receivedSeq: number) => Promise<number | null>;
  onChatMessage?: (message: ChatMessageItem) => void;
  onCommentaryEvent?: (event: CommentaryWsEvent) => void;
  onPredictionSettled?: (event: PredictionSettledEvent) => void;
  onLeaderboardEvent?: (event: LeaderboardWsEvent) => void;
}

const MAX_BACKOFF_MS = 8000;

export function useMatchSocket({
  matchId,
  initialSeq,
  enabled,
  onBallEvent,
  onGapDetected,
  onChatMessage,
  onCommentaryEvent,
  onPredictionSettled,
  onLeaderboardEvent,
}: UseMatchSocketOptions) {
  const [connectionState, setConnectionState] = useState<WsConnectionState>(
    enabled ? "connecting" : "disconnected",
  );
  const [lastSeq, setLastSeq] = useState<number>(initialSeq ?? 0);
  const [reconnectAttempt, setReconnectAttempt] = useState<number>(0);

  const lastSeqRef = useRef<number>(initialSeq ?? 0);
  const onBallRef = useRef(onBallEvent);
  const onGapRef = useRef(onGapDetected);
  const onChatRef = useRef(onChatMessage);
  const onCommentaryRef = useRef(onCommentaryEvent);
  const onSettledRef = useRef(onPredictionSettled);
  const onLeaderboardRef = useRef(onLeaderboardEvent);
  const resyncingRef = useRef(false);
  const retryTimerRef = useRef<number | null>(null);
  const manualRetryRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    onBallRef.current = onBallEvent;
  }, [onBallEvent]);

  useEffect(() => {
    onGapRef.current = onGapDetected;
  }, [onGapDetected]);

  useEffect(() => {
    onChatRef.current = onChatMessage;
  }, [onChatMessage]);

  useEffect(() => {
    onCommentaryRef.current = onCommentaryEvent;
  }, [onCommentaryEvent]);

  useEffect(() => {
    onSettledRef.current = onPredictionSettled;
  }, [onPredictionSettled]);

  useEffect(() => {
    onLeaderboardRef.current = onLeaderboardEvent;
  }, [onLeaderboardEvent]);

  // Keep lastSeqRef in sync when authoritative REST snapshot advances it.
  useEffect(() => {
    if (initialSeq !== null && initialSeq > lastSeqRef.current) {
      lastSeqRef.current = initialSeq;
      setLastSeq(initialSeq);
    }
  }, [initialSeq]);

  // Reset tracked sequence strictly when switching to a different match.
  useEffect(() => {
    const startSeq = initialSeq ?? 0;
    lastSeqRef.current = startSeq;
    setLastSeq(startSeq);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matchId]);

  useEffect(() => {
    if (!enabled || !matchId) {
      setConnectionState("disconnected");
      return;
    }

    let cancelled = false;
    let activeSocket: WebSocket | null = null;
    let attempt = 0;

    const clearRetryTimer = () => {
      if (retryTimerRef.current !== null) {
        window.clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
    };

    const connect = () => {
      if (cancelled) return;
      clearRetryTimer();
      setConnectionState(attempt === 0 ? "connecting" : "reconnecting");

      const since = Math.max(0, lastSeqRef.current);
      const url = `${clientEnv.wsUrl}/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`;
      let ws: WebSocket;
      try {
        ws = new WebSocket(url);
      } catch {
        scheduleReconnect();
        return;
      }
      activeSocket = ws;

      ws.onopen = () => {
        if (cancelled) {
          ws.close(1000, "unmounted");
          return;
        }
        attempt = 0;
        setReconnectAttempt(0);
        setConnectionState(resyncingRef.current ? "resynchronizing" : "connected");
      };

      ws.onmessage = (evt: MessageEvent) => {
        if (cancelled || typeof evt.data !== "string") return;
        let parsed: unknown;
        try {
          parsed = JSON.parse(evt.data);
        } catch {
          return;
        }
        if (typeof parsed !== "object" || parsed === null) return;
        const msgType = (parsed as { type?: unknown }).type;
        // Non-ball lanes NEVER modify the ball-only sequence cursor (lastSeqRef).
        if (msgType === "chat") {
          const msg = (parsed as { message?: unknown }).message;
          if (
            typeof msg === "object" &&
            msg !== null &&
            typeof (msg as ChatMessageItem).id === "string" &&
            typeof (msg as ChatMessageItem).text === "string" &&
            (msg as ChatMessageItem).matchId === matchId
          ) {
            onChatRef.current?.(msg as ChatMessageItem);
          }
          return;
        }
        if (msgType === "commentary") {
          const ev = parsed as Partial<CommentaryWsEvent>;
          if (
            ev.matchId === matchId &&
            typeof ev.seq === "number" &&
            Number.isInteger(ev.seq) &&
            ev.seq >= 1 &&
            typeof ev.text === "string" &&
            (ev.source === "ai" || ev.source === "template")
          ) {
            onCommentaryRef.current?.(ev as CommentaryWsEvent);
          }
          return;
        }
        if (msgType === "prediction_settled") {
          if ((parsed as { matchId?: unknown }).matchId === matchId) {
            onSettledRef.current?.(parsed as PredictionSettledEvent);
          }
          return;
        }
        if (msgType === "leaderboard") {
          if ((parsed as { matchId?: unknown }).matchId === matchId) {
            onLeaderboardRef.current?.(parsed as LeaderboardWsEvent);
          }
          return;
        }
        // Ignore ping and unknown non-ball event types.
        if (msgType !== "ball") return;
        if (!isValidBallEvent(parsed) || parsed.matchId !== matchId) return;

        const prev = lastSeqRef.current;
        // Deduplicate stale or replayed ball events.
        if (parsed.seq <= prev) return;

        // Detect sequence gap (e.g. missed event) -> resynchronize via REST snapshot.
        if (prev > 0 && parsed.seq > prev + 1) {
          if (resyncingRef.current) return;
          resyncingRef.current = true;
          setConnectionState("resynchronizing");
          void onGapRef
            .current(prev + 1, parsed.seq)
            .then((snapshotSeq) => {
              if (cancelled) return;
              if (snapshotSeq !== null && snapshotSeq > lastSeqRef.current) {
                lastSeqRef.current = snapshotSeq;
                setLastSeq(snapshotSeq);
              }
              if (parsed.seq > lastSeqRef.current) {
                lastSeqRef.current = parsed.seq;
                setLastSeq(parsed.seq);
                onBallRef.current(parsed);
              }
            })
            .catch(() => {
              // Next event or reconnect will retry resynchronization.
            })
            .finally(() => {
              resyncingRef.current = false;
              if (!cancelled && activeSocket?.readyState === WebSocket.OPEN) {
                setConnectionState("connected");
              }
            });
          return;
        }

        lastSeqRef.current = parsed.seq;
        setLastSeq(parsed.seq);
        onBallRef.current(parsed);
      };

      ws.onclose = (ev: CloseEvent) => {
        if (cancelled) return;
        // Policy violation (1008) is not blindly retried immediately.
        if (ev.code === 1008) {
          setConnectionState("disconnected");
          return;
        }
        scheduleReconnect();
      };

      ws.onerror = () => {
        // onclose will handle backoff scheduling reliably.
      };
    };

    const scheduleReconnect = () => {
      if (cancelled) return;
      attempt += 1;
      setReconnectAttempt(attempt);
      setConnectionState("reconnecting");
      const delayMs = Math.min(500 * 2 ** Math.min(attempt - 1, 4), MAX_BACKOFF_MS);
      clearRetryTimer();
      retryTimerRef.current = window.setTimeout(connect, delayMs);
    };

    manualRetryRef.current = () => {
      if (cancelled) return;
      attempt = 0;
      setReconnectAttempt(0);
      if (activeSocket) {
        activeSocket.onclose = null;
        activeSocket.close(1000, "manual reconnect");
        activeSocket = null;
      }
      connect();
    };

    connect();

    return () => {
      cancelled = true;
      manualRetryRef.current = null;
      clearRetryTimer();
      if (activeSocket) {
        activeSocket.onclose = null;
        activeSocket.close(1000, "cleanup");
        activeSocket = null;
      }
    };
  }, [enabled, matchId]);

  const reconnectNow = useCallback(() => {
    manualRetryRef.current?.();
  }, []);

  return { connectionState, lastSeq, reconnectAttempt, reconnectNow } as const;
}
