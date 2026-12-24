import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMatchSocket } from "../../hooks/useMatchSocket";
import { ApiError, fetchMatchDetail, fetchMatches } from "../../lib/api";
import { AuthProvider } from "../../lib/auth";
import { parseRoute } from "../../lib/router";
import { MatchCentrePage } from "../../pages/MatchCentrePage";
import type { BallEvent, InningsDetail, MatchDetailResponse } from "../../types/match";
import { BattingScorecardTable } from "./BattingScorecardTable";
import { BowlingScorecardTable } from "./BowlingScorecardTable";
import { LiveScoreboard } from "./LiveScoreboard";
import { RecentBallTimeline } from "./RecentBallTimeline";

// Deterministic test fixtures (NOT live app data).
function makeBall(overrides: Partial<BallEvent> = {}): BallEvent {
  return {
    type: "ball",
    v: 1,
    seq: 10,
    matchId: "demo",
    cycle: 1,
    innings: 2,
    over: 2,
    ballInOver: 1,
    deliveryIndex: 7,
    isLegal: true,
    extraType: null,
    runsBatter: 4,
    runsExtras: 0,
    totalRuns: 4,
    isWicket: false,
    dismissalType: null,
    batterId: "p1",
    batter: "Fixture Batter",
    nonStrikerId: "p2",
    nonStriker: "Fixture Partner",
    bowlerId: "b1",
    bowler: "Fixture Bowler",
    battingTeam: "CSF",
    bowlingTeam: "DCS",
    scoreboard: {
      runs: 24,
      wickets: 1,
      legalDeliveries: 7,
      overs: "1.1",
      runRate: 20.57,
      target: 35,
    },
    commentary: { source: "template", text: "1.1: FOUR through cover." },
    transition: null,
    cycleResult: null,
    createdAt: "2026-12-24T08:00:00+00:00",
    ...overrides,
  };
}

function makeInnings(overrides: Partial<InningsDetail> = {}): InningsDetail {
  return {
    inningsNo: 2,
    status: "in_progress",
    battingTeam: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
    bowlingTeam: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
    totalRuns: 24,
    wickets: 1,
    legalDeliveries: 7,
    overs: "1.1",
    runRate: 20.57,
    target: 35,
    strikerId: "p1",
    nonStrikerId: "p2",
    currentBowlerId: "b1",
    battingScorecard: [
      {
        playerId: "p1",
        name: "Fixture Batter",
        battingOrder: 1,
        runs: 18,
        balls: 5,
        fours: 3,
        sixes: 1,
        strikeRate: 360.0,
        isOut: false,
        dismissalType: null,
      },
      {
        playerId: "p2",
        name: "Fixture Partner",
        battingOrder: 2,
        runs: 6,
        balls: 2,
        fours: 1,
        sixes: 0,
        strikeRate: 300.0,
        isOut: true,
        dismissalType: "caught",
      },
      {
        playerId: "p3",
        name: "Fixture Bench",
        battingOrder: 3,
        runs: 0,
        balls: 0,
        fours: 0,
        sixes: 0,
        strikeRate: 0,
        isOut: false,
        dismissalType: null,
      },
    ],
    bowlingScorecard: [
      {
        playerId: "b1",
        name: "Fixture Bowler",
        legalBalls: 6,
        overs: "1.0",
        runsConceded: 12,
        wickets: 1,
      },
      {
        playerId: "b2",
        name: "Fixture Zero",
        legalBalls: 0,
        overs: "0.0",
        runsConceded: 1,
        wickets: 0,
      },
    ],
    currentOverDeliveries: [makeBall()],
    ...overrides,
  };
}

function makeDetail(overrides: Partial<MatchDetailResponse> = {}): MatchDetailResponse {
  return {
    id: "demo",
    title: "Deccan Strikers vs Coastal Falcons",
    status: "live",
    oversPerInnings: 6,
    teamA: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
    teamB: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
    lastSeq: 10,
    cycle: 1,
    activeInningsNo: 2,
    innings: [
      makeInnings({
        inningsNo: 1,
        status: "completed",
        battingTeam: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
        bowlingTeam: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
        totalRuns: 34,
        wickets: 4,
        legalDeliveries: 36,
        overs: "6.0",
        runRate: 5.67,
        target: null,
        strikerId: null,
        nonStrikerId: null,
        currentBowlerId: null,
        currentOverDeliveries: [],
      }),
      makeInnings(),
    ],
    latestCompletedCycle: null,
    ...overrides,
  };
}

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  static OPEN = 1;
  url: string;
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  open() {
    this.readyState = 1;
    this.onopen?.();
  }

  emit(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }

  close() {
    this.closed = true;
    this.readyState = 3;
    this.onclose?.({ code: 1006 } as CloseEvent);
  }
}

describe("Route parsing and API client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses /matches/:matchId safely", () => {
    expect(parseRoute("/matches/demo")).toEqual({ name: "match", matchId: "demo" });
    expect(parseRoute("/matches/my%20match/")).toEqual({ name: "match", matchId: "my match" });
    expect(parseRoute("/matches")).toEqual({ name: "matches" });
    expect(parseRoute("/leaderboard")).toEqual({ name: "leaderboard" });
  });

  it("throws typed ApiError on 404 and malformed payloads", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Match not found." }), { status: 404 }),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ wrong: [] }), { status: 200 }));

    await expect(fetchMatchDetail("missing")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      message: "Match not found.",
    });
    await expect(fetchMatches()).rejects.toBeInstanceOf(ApiError);
  });
});

describe("Match Centre components", () => {
  it("renders chase scoreboard metrics accurately", () => {
    render(<LiveScoreboard innings={makeInnings()} oversPerInnings={6} isLiveView />);
    expect(screen.getByText("24")).toBeInTheDocument();
    expect(screen.getByText("1.1")).toBeInTheDocument();
    expect(screen.getByText("35")).toBeInTheDocument();
    expect(screen.getAllByText("29")).toHaveLength(2); // StatPill + chase summary line
    expect(screen.getByText(/need/i)).toHaveTextContent("need 11 runs from 29 balls");
  });

  it("renders batting & bowling scorecards including dismissal, did not bat, and 0-ball econ", () => {
    const inn = makeInnings({ status: "completed" });
    render(
      <>
        <BattingScorecardTable
          rows={inn.battingScorecard}
          strikerId={null}
          inningsStatus="completed"
        />
        <BowlingScorecardTable rows={inn.bowlingScorecard} />
      </>,
    );
    expect(screen.getByText("not out")).toBeInTheDocument();
    expect(screen.getByText("caught")).toBeInTheDocument();
    expect(screen.getByText("did not bat")).toBeInTheDocument();
    expect(screen.getByText("12.00")).toBeInTheDocument(); // 12 * 6 / 6
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(1);
  });

  it("renders ball timeline outcomes with Template vs AI badges", () => {
    const deliveries = [
      makeBall({ seq: 1, runsBatter: 0, totalRuns: 0, isWicket: false, commentary: null }),
      makeBall({ seq: 2, runsBatter: 4, totalRuns: 4, commentary: null }),
      makeBall({ seq: 3, runsBatter: 6, totalRuns: 6, commentary: null }),
      makeBall({ seq: 4, isWicket: true, dismissalType: "bowled", commentary: null }),
      makeBall({ seq: 5, isLegal: false, extraType: "wide", runsBatter: 0, totalRuns: 1 }),
      makeBall({
        seq: 6,
        over: 3,
        isLegal: false,
        extraType: "no_ball",
        runsBatter: 1,
        totalRuns: 2,
        commentary: { source: "ai", text: "AI line for no-ball." },
      }),
    ];
    render(<RecentBallTimeline deliveries={deliveries} />);
    expect(screen.getByLabelText(/dot ball/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/four by/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/six by/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/wicket/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/wide/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/no ball/i)).toBeInTheDocument();
    expect(screen.getByText("AI")).toBeInTheDocument();
    expect(screen.getByText("AI line for no-ball.")).toBeInTheDocument();
  });
});

describe("useMatchSocket and MatchCentrePage live integration", () => {
  beforeEach(() => {
    MockWebSocket.instances = [];
    vi.stubGlobal("WebSocket", MockWebSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("deduplicates stale balls, ignores pings, detects gaps, and cleans up on unmount", async () => {
    const applied: number[] = [];
    const onGap = vi.fn(async () => 13);

    function Harness() {
      const { connectionState, lastSeq } = useMatchSocket({
        matchId: "demo",
        initialSeq: 10,
        enabled: true,
        onBallEvent: (b) => applied.push(b.seq),
        onGapDetected: onGap,
      });
      return (
        <div>
          <span data-testid="state">{connectionState}</span>
          <span data-testid="seq">{lastSeq}</span>
        </div>
      );
    }

    const { unmount } = render(<Harness />);
    const ws = MockWebSocket.instances[0];
    act(() => ws.open());
    expect(screen.getByTestId("state")).toHaveTextContent("connected");

    act(() => {
      ws.emit({ type: "ping", ts: "2026-12-24T08:00:00Z" });
      ws.emit(makeBall({ seq: 9 })); // stale
      ws.emit(makeBall({ seq: 10 })); // duplicate
      ws.emit(makeBall({ seq: 11 })); // next in sequence
    });
    expect(applied).toEqual([11]);
    expect(screen.getByTestId("seq")).toHaveTextContent("11");

    // Sequence gap (11 -> 14) triggers REST snapshot recovery!
    act(() => {
      ws.emit(makeBall({ seq: 14 }));
    });
    await waitFor(() => {
      expect(onGap).toHaveBeenCalledWith(12, 14);
      expect(screen.getByTestId("seq")).toHaveTextContent("14");
    });

    unmount();
    expect(ws.closed).toBe(true);
  });

  it("handles interleaved commentary/chat/settlement/ping lanes without false resync and reconnects from exact cursor", async () => {
    vi.useFakeTimers();
    const applied: number[] = [];
    const onGap = vi.fn(async () => 16);

    function Harness() {
      const { connectionState, lastSeq } = useMatchSocket({
        matchId: "demo",
        initialSeq: 10,
        enabled: true,
        onBallEvent: (b) => applied.push(b.seq),
        onGapDetected: onGap,
      });
      return (
        <div>
          <span data-testid="state">{connectionState}</span>
          <span data-testid="seq">{lastSeq}</span>
        </div>
      );
    }

    try {
      const { unmount } = render(<Harness />);
      const ws1 = MockWebSocket.instances[0];
      expect(ws1.url).toContain("since=10");
      act(() => ws1.open());

      // Interleave every non-ball event lane between consecutive balls 11 -> 12 -> 13.
      act(() => {
        ws1.emit(makeBall({ seq: 11 }));
        ws1.emit({
          type: "commentary",
          v: 1,
          matchId: "demo",
          seq: 11,
          source: "ai",
          model: "test-model",
          text: "Crisp shot through cover.",
          createdAt: "2026-12-24T08:00:01+00:00",
        });
        ws1.emit({
          type: "chat",
          message: {
            id: "chat-1",
            matchId: "demo",
            userId: "u1",
            name: "Fan",
            text: "What a shot!",
            createdAt: "2026-12-24T08:00:02+00:00",
          },
        });
        ws1.emit({ type: "ping", ts: "2026-12-24T08:00:03+00:00" });
        ws1.emit(makeBall({ seq: 12 }));
        ws1.emit({
          type: "prediction_settled",
          v: 1,
          matchId: "demo",
          cycle: 1,
          innings: 2,
          over: 2,
          actualRuns: 8,
          actualBucket: "6-10",
          settledCount: 1,
          seq: 12,
          createdAt: "2026-12-24T08:00:04+00:00",
        });
        ws1.emit({
          type: "leaderboard",
          v: 1,
          matchId: "demo",
          cycle: 1,
          innings: 2,
          over: 2,
          seq: 12,
          entries: [],
          createdAt: "2026-12-24T08:00:04+00:00",
        });
        ws1.emit(makeBall({ seq: 12 })); // duplicate ball must not double-apply
        ws1.emit(makeBall({ seq: 13 }));
      });

      expect(applied).toEqual([11, 12, 13]);
      expect(onGap).not.toHaveBeenCalled();
      expect(screen.getByTestId("state")).toHaveTextContent("connected");
      expect(screen.getByTestId("seq")).toHaveTextContent("13");

      // Unexpected disconnect -> backoff reconnect resumes strictly from since=13.
      act(() => ws1.close());
      expect(screen.getByTestId("state")).toHaveTextContent("reconnecting");
      act(() => {
        vi.advanceTimersByTime(500);
      });
      expect(MockWebSocket.instances).toHaveLength(2);
      const ws2 = MockWebSocket.instances[1];
      expect(ws2.url).toContain("matchId=demo&since=13");
      act(() => ws2.open());

      // Replayed duplicates after reconnect ignored; consecutive ball 14 applies cleanly.
      act(() => {
        ws2.emit(makeBall({ seq: 12 }));
        ws2.emit(makeBall({ seq: 13 }));
        ws2.emit(makeBall({ seq: 14 }));
      });
      expect(applied).toEqual([11, 12, 13, 14]);
      expect(onGap).not.toHaveBeenCalled();
      expect(screen.getByTestId("seq")).toHaveTextContent("14");

      // Genuine ball gap (14 -> 17) triggers REST snapshot recovery.
      await act(async () => {
        ws2.emit(makeBall({ seq: 17 }));
        await Promise.resolve();
      });
      expect(onGap).toHaveBeenCalledTimes(1);
      expect(onGap).toHaveBeenCalledWith(15, 17);
      expect(screen.getByTestId("seq")).toHaveTextContent("17");
      expect(applied).toEqual([11, 12, 13, 14, 17]);

      unmount();
      expect(ws2.closed).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("loads match, applies live ball event, switches innings, and handles 404", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/commentary")) {
        return new Response(JSON.stringify({ matchId: "demo", commentary: [] }), { status: 200 });
      }
      if (url.includes("/summaries")) {
        return new Response(JSON.stringify({ matchId: "demo", summaries: [] }), { status: 200 });
      }
      if (url.includes("/leaderboard")) {
        return new Response(
          JSON.stringify({ matchId: "demo", rankingMode: "sequential_tiebreak", entries: [] }),
          { status: 200 },
        );
      }
      if (url.includes("/chat")) {
        return new Response(JSON.stringify({ matchId: "demo", messages: [] }), { status: 200 });
      }
      return new Response(JSON.stringify(makeDetail()), { status: 200 });
    });
    const onNavigate = vi.fn();

    render(
      <AuthProvider>
        <MatchCentrePage matchId="demo" onNavigate={onNavigate} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Deccan Strikers vs Coastal Falcons")).toBeInTheDocument();
    });
    expect(screen.getByText("24")).toBeInTheDocument();

    // Open socket and emit seq 11 updating scoreboard to 30/1!
    await waitFor(() => {
      expect(MockWebSocket.instances.length).toBeGreaterThanOrEqual(1);
    });
    const ws = MockWebSocket.instances[0];
    act(() => {
      ws.open();
      ws.emit(
        makeBall({
          seq: 11,
          runsBatter: 6,
          totalRuns: 6,
          scoreboard: {
            runs: 30,
            wickets: 1,
            legalDeliveries: 8,
            overs: "1.2",
            runRate: 22.5,
            target: 35,
          },
        }),
      );
    });
    await waitFor(() => {
      expect(screen.getByText("30")).toBeInTheDocument();
    });

    // Switch to historical Innings 1 tab
    fireEvent.click(screen.getByRole("tab", { name: /inn 1/i }));
    expect(screen.getByText("34")).toBeInTheDocument();
    expect(screen.getByText("6.0")).toBeInTheDocument();
  });

  it("renders Match not found state on 404", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/commentary")) {
        return new Response(JSON.stringify({ matchId: "demo", commentary: [] }), { status: 200 });
      }
      if (url.includes("/summaries")) {
        return new Response(JSON.stringify({ matchId: "demo", summaries: [] }), { status: 200 });
      }
      if (url.includes("/leaderboard")) {
        return new Response(
          JSON.stringify({ matchId: "missing", rankingMode: "sequential_tiebreak", entries: [] }),
          { status: 200 },
        );
      }
      if (url.includes("/chat")) {
        return new Response(JSON.stringify({ matchId: "missing", messages: [] }), { status: 200 });
      }
      return new Response(JSON.stringify({ detail: "Match not found." }), { status: 404 });
    });
    render(
      <AuthProvider>
        <MatchCentrePage matchId="missing" onNavigate={vi.fn()} />
      </AuthProvider>,
    );
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /match not found/i })).toBeInTheDocument();
    });
  });
});
