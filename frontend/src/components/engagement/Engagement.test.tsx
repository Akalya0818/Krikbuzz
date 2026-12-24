import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMatchSocket } from "../../hooks/useMatchSocket";
import { AuthProvider } from "../../lib/auth";
import type {
  ChatMessageItem,
  LeaderboardEntry,
  PredictionItem,
} from "../../types/engagement";
import type { MatchDetailResponse } from "../../types/match";
import { ChatPanel } from "../chat/ChatPanel";
import { LeaderboardTable } from "../leaderboard/LeaderboardTable";
import { PredictionCard } from "../predictions/PredictionCard";

function makeMatch(): MatchDetailResponse {
  return {
    id: "demo",
    title: "Deccan Strikers vs Coastal Falcons",
    status: "live",
    oversPerInnings: 6,
    teamA: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
    teamB: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
    lastSeq: 12,
    cycle: 7,
    activeInningsNo: 1,
    innings: [
      {
        inningsNo: 1,
        status: "in_progress",
        battingTeam: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
        bowlingTeam: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
        totalRuns: 18,
        wickets: 1,
        legalDeliveries: 6, // Over 1 complete, Over 2 not started unless wide/no-ball in currentOverDeliveries
        overs: "1.0",
        runRate: 18.0,
        target: null,
        strikerId: "p1",
        nonStrikerId: "p2",
        currentBowlerId: "b1",
        battingScorecard: [],
        bowlingScorecard: [],
        currentOverDeliveries: [],
      },
    ],
    latestCompletedCycle: null,
  };
}

function makePrediction(overrides: Partial<PredictionItem> = {}): PredictionItem {
  return {
    id: "pred-1",
    matchId: "demo",
    cycle: 7,
    innings: 1,
    over: 2,
    bucket: "6-10",
    status: "pending",
    actualRuns: null,
    actualBucket: null,
    points: null,
    createdAt: "2026-12-24T08:00:00+00:00",
    settledAt: null,
    ...overrides,
  };
}

function makeChatMsg(overrides: Partial<ChatMessageItem> = {}): ChatMessageItem {
  return {
    id: "m1",
    matchId: "demo",
    userId: "u1",
    name: "Aarav",
    text: "Great shot!",
    createdAt: "2026-12-24T08:00:00+00:00",
    ...overrides,
  };
}

class MockSocket {
  static instances: MockSocket[] = [];
  url: string;
  readyState: number = WebSocket.CONNECTING;
  onopen: (() => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockSocket.instances.push(this);
  }
  open() {
    this.readyState = WebSocket.OPEN;
    this.onopen?.();
  }
  emit(payload: unknown) {
    this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(payload) }));
  }
  close() {
    this.readyState = WebSocket.CLOSED;
  }
}

describe("Predictions UI (M16)", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("prompts unauthenticated fans to sign in before predicting", () => {
    const onOpenAuth = vi.fn();
    render(
      <AuthProvider>
        <PredictionCard match={makeMatch()} refreshTrigger={0} onOpenAuth={onOpenAuth} />
      </AuthProvider>,
    );

    const btn = screen.getByRole("button", { name: /sign in to predict/i });
    expect(btn).toBeInTheDocument();
    fireEvent.click(btn);
    expect(onOpenAuth).toHaveBeenCalledTimes(1);
  });

  it("submits prediction with explicit cycle and displays settled/void results", async () => {
    window.localStorage.setItem("krikbuzz_auth_token", "test-jwt-token");
    const submittedBodies: unknown[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/auth/me")) {
        return new Response(
          JSON.stringify({ id: "u1", email: "fan@example.com", name: "Aarav", role: "fan" }),
          { status: 200 },
        );
      }
      if (url.endsWith("/predictions/me")) {
        return new Response(
          JSON.stringify({
            predictions: [
              makePrediction({
                id: "pred-settled",
                over: 1,
                status: "settled",
                actualRuns: 8,
                actualBucket: "6-10",
                points: 10,
                settledAt: "2026-12-24T08:01:00+00:00",
              }),
              makePrediction({
                id: "pred-void",
                over: 6,
                status: "void",
              }),
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/predictions") && init?.method === "POST") {
        submittedBodies.push(JSON.parse(String(init.body)));
        return new Response(JSON.stringify(makePrediction({ id: "pred-new", over: 2, bucket: "11+" })), {
          status: 201,
        });
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <AuthProvider>
        <PredictionCard match={makeMatch()} refreshTrigger={0} onOpenAuth={vi.fn()} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/settled/i)).toBeInTheDocument();
      expect(screen.getByText(/\+10 pts/i)).toBeInTheDocument();
      expect(screen.getByText(/void/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("radio", { name: /11\+ runs/i }));
    fireEvent.click(screen.getByRole("button", { name: /lock prediction/i }));

    await waitFor(() => {
      expect(screen.getByText(/prediction saved/i)).toBeInTheDocument();
    });

    expect(submittedBodies).toEqual([
      {
        innings: 1,
        over: 2,
        bucket: "11+",
        cycle: 7,
      },
    ]);
  });

  it("handles 409 conflict without claiming prediction was saved", async () => {
    window.localStorage.setItem("krikbuzz_auth_token", "test-jwt-token");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/auth/me")) {
        return new Response(
          JSON.stringify({ id: "u1", email: "fan@example.com", name: "Aarav", role: "fan" }),
          { status: 200 },
        );
      }
      if (url.endsWith("/predictions/me")) {
        return new Response(JSON.stringify({ predictions: [] }), { status: 200 });
      }
      if (url.endsWith("/predictions") && init?.method === "POST") {
        return new Response(JSON.stringify({ detail: "Over 2 has already started." }), {
          status: 409,
        });
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <AuthProvider>
        <PredictionCard match={makeMatch()} refreshTrigger={0} onOpenAuth={vi.fn()} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("radio", { name: /0–5 runs/i })).toBeEnabled();
    });

    fireEvent.click(screen.getByRole("radio", { name: /0–5 runs/i }));
    fireEvent.click(screen.getByRole("button", { name: /lock prediction/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/already started/i);
    });
    expect(screen.queryByText(/prediction saved/i)).not.toBeInTheDocument();
  });

  it("locks an over immediately when an illegal delivery exists in currentOverDeliveries", async () => {
    window.localStorage.setItem("krikbuzz_auth_token", "test-jwt-token");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/auth/me")) {
        return new Response(
          JSON.stringify({ id: "u1", email: "fan@example.com", name: "Aarav", role: "fan" }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ predictions: [] }), { status: 200 });
    });

    const m = makeMatch();
    m.innings[0].currentOverDeliveries = [
      {
        type: "ball",
        v: 1,
        seq: 13,
        matchId: "demo",
        cycle: 7,
        innings: 1,
        over: 2,
        ballInOver: null,
        deliveryIndex: 7,
        isLegal: false,
        extraType: "wide",
        runsBatter: 0,
        runsExtras: 1,
        totalRuns: 1,
        isWicket: false,
        dismissalType: null,
        batterId: "p1",
        batter: "Batter",
        nonStrikerId: "p2",
        nonStriker: "Partner",
        bowlerId: "b1",
        bowler: "Bowler",
        battingTeam: "DCS",
        bowlingTeam: "CSF",
        scoreboard: {
          runs: 19,
          wickets: 1,
          legalDeliveries: 6,
          overs: "1.0",
          runRate: 19.0,
          target: null,
        },
        commentary: null,
        transition: null,
        cycleResult: null,
        createdAt: "2026-12-24T08:00:05+00:00",
      },
    ];

    render(
      <AuthProvider>
        <PredictionCard match={m} refreshTrigger={0} onOpenAuth={vi.fn()} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^over 3$/i })).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /^over 2$/i })).not.toBeInTheDocument();
  });
});

describe("Leaderboard UI (M16)", () => {
  it("preserves exact backend ordering and highlights only matching current user", () => {
    const entries: LeaderboardEntry[] = [
      {
        rank: 1,
        userId: "u-top",
        name: "Maya",
        totalPoints: 23,
        exactHits: 2,
        adjacentHits: 1,
        settledCount: 3,
        cyclePoints: { "7": 23 },
        lastSettledAt: "2026-12-24T08:02:00+00:00",
      },
      {
        rank: 2,
        userId: "u-me",
        name: "Aarav",
        totalPoints: 13,
        exactHits: 1,
        adjacentHits: 1,
        settledCount: 2,
        cyclePoints: { "7": 13 },
        lastSettledAt: "2026-12-24T08:02:00+00:00",
      },
    ];

    render(
      <LeaderboardTable
        entries={entries}
        currentUserId="u-me"
        loading={false}
        error={null}
        onRetry={vi.fn()}
      />,
    );

    const rows = screen.getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Maya");
    expect(rows[1]).not.toHaveAttribute("data-current-user");
    expect(rows[2]).toHaveTextContent("Aarav");
    expect(rows[2]).toHaveAttribute("data-current-user", "true");
    expect(screen.getByText("You")).toBeInTheDocument();
  });

  it("renders empty and error retry states cleanly", () => {
    const onRetry = vi.fn();
    const { rerender } = render(
      <LeaderboardTable
        entries={[]}
        currentUserId={null}
        loading={false}
        error={null}
        onRetry={onRetry}
      />,
    );
    expect(screen.getByText(/no standings yet/i)).toBeInTheDocument();

    rerender(
      <LeaderboardTable
        entries={[]}
        currentUserId={null}
        loading={false}
        error="Backend down"
        onRetry={onRetry}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

describe("Fan Chat UI (M16)", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders history safely as plain text (no XSS) and deduplicates live WS messages", async () => {
    const xssPayload = "<script>window.__xss=true</script>";
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          matchId: "demo",
          messages: [
            makeChatMsg({ id: "c1", text: xssPayload, createdAt: "2026-12-24T08:00:01+00:00" }),
          ],
        }),
        { status: 200 },
      ),
    );

    const { rerender } = render(
      <AuthProvider>
        <ChatPanel matchId="demo" incomingMessages={[]} onOpenAuth={vi.fn()} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(xssPayload)).toBeInTheDocument();
    });
    expect((window as unknown as { __xss?: boolean }).__xss).toBeUndefined();

    // Push duplicate c1 + new c2 via WS prop
    rerender(
      <AuthProvider>
        <ChatPanel
          matchId="demo"
          incomingMessages={[
            makeChatMsg({ id: "c1", text: xssPayload, createdAt: "2026-12-24T08:00:01+00:00" }),
            makeChatMsg({ id: "c2", text: "What a six!", createdAt: "2026-12-24T08:00:02+00:00" }),
          ]}
          onOpenAuth={vi.fn()}
        />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("What a six!")).toBeInTheDocument();
    });
    expect(screen.getAllByText(xssPayload)).toHaveLength(1);
  });

  it("handles 201 approved, 422 rejected, 429 rate-limit Retry-After, and 503 fail-closed moderation", async () => {
    window.localStorage.setItem("krikbuzz_auth_token", "test-jwt-token");
    let postCall = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/auth/me")) {
        return new Response(
          JSON.stringify({ id: "u1", email: "fan@example.com", name: "Aarav", role: "fan" }),
          { status: 200 },
        );
      }
      if (url.includes("/chat") && init?.method !== "POST") {
        return new Response(JSON.stringify({ matchId: "demo", messages: [] }), { status: 200 });
      }
      if (url.includes("/chat") && init?.method === "POST") {
        postCall += 1;
        if (postCall === 1) {
          return new Response(JSON.stringify(makeChatMsg({ id: "ok-1", text: "Clean message" })), {
            status: 201,
          });
        }
        if (postCall === 2) {
          return new Response(JSON.stringify({ detail: "Message rejected by moderation." }), {
            status: 422,
          });
        }
        if (postCall === 3) {
          return new Response(JSON.stringify({ detail: "Moderation unavailable" }), {
            status: 503,
          });
        }
        return new Response(JSON.stringify({ detail: "Rate limit exceeded" }), {
          status: 429,
          headers: { "Retry-After": "8" },
        });
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <AuthProvider>
        <ChatPanel matchId="demo" incomingMessages={[]} onOpenAuth={vi.fn()} />
      </AuthProvider>,
    );

    const textarea = await screen.findByPlaceholderText(/share a reaction/i);

    // 1. Clean -> 201 published
    fireEvent.change(textarea, { target: { value: "Clean message" } });
    fireEvent.click(screen.getByRole("button", { name: /^send$/i }));
    await waitFor(() => {
      expect(screen.getByText("Clean message")).toBeInTheDocument();
    });

    // 2. Rejected -> 422 NOT published to chat log (draft stays editable in textarea)
    fireEvent.change(textarea, { target: { value: "Bad text" } });
    fireEvent.click(screen.getByRole("button", { name: /^send$/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/not published to the match chat/i);
    });
    expect(screen.getByRole("log")).not.toHaveTextContent("Bad text");

    // 3. Outage -> 503 fail-closed
    fireEvent.change(textarea, { target: { value: "During outage" } });
    fireEvent.click(screen.getByRole("button", { name: /^send$/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/temporarily unavailable/i);
    });
    expect(screen.getByRole("log")).not.toHaveTextContent("During outage");

    // 4. Rate limited -> 429 Retry-After countdown
    fireEvent.change(textarea, { target: { value: "Too fast" } });
    fireEvent.click(screen.getByRole("button", { name: /^send$/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/wait 8s/i);
    });
    expect(screen.getByRole("button", { name: /wait 8s/i })).toBeDisabled();
  });
});

describe("WebSocket engagement callbacks keep ball-only seq cursor intact (M16)", () => {
  beforeEach(() => {
    MockSocket.instances = [];
    vi.stubGlobal("WebSocket", MockSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("dispatches chat, prediction_settled, and leaderboard without mutating lastSeq or triggering gap recovery", () => {
    const onBall = vi.fn();
    const onGap = vi.fn(async () => null);
    const onChat = vi.fn();
    const onSettled = vi.fn();
    const onLeaderboard = vi.fn();

    function Harness() {
      const { lastSeq } = useMatchSocket({
        matchId: "demo",
        initialSeq: 20,
        enabled: true,
        onBallEvent: onBall,
        onGapDetected: onGap,
        onChatMessage: onChat,
        onPredictionSettled: onSettled,
        onLeaderboardEvent: onLeaderboard,
      });
      return <span data-testid="seq">{lastSeq}</span>;
    }

    render(<Harness />);
    const ws = MockSocket.instances[0];
    act(() => ws.open());

    act(() => {
      ws.emit({ type: "chat", message: makeChatMsg({ id: "w1", matchId: "demo" }) });
      ws.emit({
        type: "prediction_settled",
        v: 1,
        matchId: "demo",
        cycle: 7,
        innings: 1,
        over: 1,
        actualRuns: 9,
        actualBucket: "6-10",
        settledCount: 2,
        seq: 20,
        createdAt: "2026-12-24T08:01:00+00:00",
      });
      ws.emit({
        type: "leaderboard",
        v: 1,
        matchId: "demo",
        cycle: 7,
        innings: 1,
        over: 1,
        seq: 20,
        entries: [],
        createdAt: "2026-12-24T08:01:00+00:00",
      });
    });

    expect(onChat).toHaveBeenCalledTimes(1);
    expect(onSettled).toHaveBeenCalledTimes(1);
    expect(onLeaderboard).toHaveBeenCalledTimes(1);
    expect(onBall).not.toHaveBeenCalled();
    expect(onGap).not.toHaveBeenCalled();
    expect(screen.getByTestId("seq")).toHaveTextContent("20");
  });
});
