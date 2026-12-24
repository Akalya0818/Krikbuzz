import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMatchSocket } from "../../hooks/useMatchSocket";
import type { CommentaryEntry, InningsSummaryResponse } from "../../types/ai";
import { AICommentaryPanel } from "./AICommentaryPanel";
import { AskTheMatchPanel } from "./AskTheMatchPanel";
import { InningsSummaryPanel } from "./InningsSummaryPanel";

function makeCommentary(overrides: Partial<CommentaryEntry> = {}): CommentaryEntry {
  return {
    seq: 1,
    text: "0.1: Single to mid-on.",
    source: "template",
    model: null,
    createdAt: "2026-12-24T08:00:00+00:00",
    updatedAt: "2026-12-24T08:00:00+00:00",
    ...overrides,
  };
}

function makeSummary(overrides: Partial<InningsSummaryResponse> = {}): InningsSummaryResponse {
  return {
    matchId: "demo",
    cycle: 10,
    inningsNo: 1,
    inningsId: "inn-1",
    highlights: [
      "Deccan Strikers finished on 52/3 in 6.0 overs (RR 8.67).",
      "Arjun Rao scored 28 runs off 15 balls; Kabir Sen took 2 wickets for 14 runs in 2.0 overs.",
      "Death overs produced 21 runs for 1 wicket.",
    ],
    source: "template",
    model: null,
    cached: false,
    fallbackReason: "provider_unavailable",
    createdAt: "2026-12-24T08:10:00+00:00",
    overview: {
      matchId: "demo",
      cycle: 10,
      inningsNo: 1,
      battingTeam: "Deccan Strikers",
      bowlingTeam: "Coastal Falcons",
      totalRuns: 52,
      wickets: 3,
      legalDeliveries: 36,
      overs: "6.0",
      runRate: 8.67,
      extras: 3,
      fours: 5,
      sixes: 2,
      target: null,
      resultSummary: null,
    },
    battingAnalysis: {
      topPerformers: [{ name: "Arjun Rao", runs: 28, balls: 15 }],
    },
    bowlingAnalysis: {
      bestPerformers: [{ name: "Kabir Sen", overs: "2.0", runsConceded: 14, wickets: 2 }],
    },
    progression: {
      phases: {
        powerplay: { oversRange: "1-2", runs: 14, wickets: 1, legalBalls: 12, runRate: 7.0 },
        death: { oversRange: "5-6", runs: 21, wickets: 1, legalBalls: 12, runRate: 10.5 },
      },
    },
    turningPoints: [],
    assessment: "Deccan Strikers posted 52/3 in 6.0 overs.",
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

describe("AI Live Commentary UI (M17)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders commentary chronologically, deduplicates, upgrades template->AI, and never downgrades AI->template", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          matchId: "demo",
          commentary: [
            makeCommentary({ seq: 2, text: "0.2: Driven for four.", source: "template" }),
            makeCommentary({
              seq: 1,
              text: "0.1: AI line for opening ball.",
              source: "ai",
              model: "llama-3.1-8b-instant",
            }),
          ],
        }),
        { status: 200 },
      ),
    );

    const { rerender } = render(<AICommentaryPanel matchId="demo" incomingEvents={[]} />);

    await waitFor(() => {
      expect(screen.getByText("0.1: AI line for opening ball.")).toBeInTheDocument();
      expect(screen.getByText("0.2: Driven for four.")).toBeInTheDocument();
    });

    const log = screen.getByRole("log");
    const items = log.querySelectorAll("article");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Ball #1");
    expect(items[0]).toHaveAttribute("data-commentary-source", "ai");
    expect(items[1]).toHaveTextContent("Ball #2");
    expect(items[1]).toHaveAttribute("data-commentary-source", "template");

    // WS upgrades seq 2 to AI and attempts stale template downgrade on seq 1 (must ignore downgrade!).
    rerender(
      <AICommentaryPanel
        matchId="demo"
        incomingEvents={[
          {
            type: "commentary",
            v: 1,
            matchId: "demo",
            seq: 1,
            source: "template",
            model: null,
            text: "Should never overwrite AI",
            createdAt: "2026-12-24T08:00:05+00:00",
          },
          {
            type: "commentary",
            v: 1,
            matchId: "demo",
            seq: 2,
            source: "ai",
            model: "llama-3.1-8b-instant",
            text: "0.2: Crisp cover drive for four!",
            createdAt: "2026-12-24T08:00:06+00:00",
          },
        ]}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("0.2: Crisp cover drive for four!")).toBeInTheDocument();
    });
    expect(screen.queryByText("Should never overwrite AI")).not.toBeInTheDocument();
    expect(screen.getByText("0.1: AI line for opening ball.")).toBeInTheDocument();
  });

  it("shows honest empty state and template-only notice", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ matchId: "demo", commentary: [] }), { status: 200 }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            matchId: "demo",
            commentary: [makeCommentary({ seq: 5, text: "Template line." })],
          }),
          { status: 200 },
        ),
      );

    render(<AICommentaryPanel matchId="demo" incomingEvents={[]} />);
    await waitFor(() => {
      expect(screen.getByText(/no commentary yet/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /refresh commentary/i }));
    await waitFor(() => {
      expect(screen.getByText(/template only/i)).toBeInTheDocument();
      expect(screen.getByText(/deterministic template commentary/i)).toBeInTheDocument();
    });
  });

  it("shows error state with retry when commentary endpoint fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Service error" }), { status: 500 }),
    );
    render(<AICommentaryPanel matchId="demo" incomingEvents={[]} />);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/service error/i);
    });
  });
});

describe("Ask the Match UI (M17)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("validates empty question, prevents duplicate submits while loading, and renders grounded answer safely", async () => {
    let resolveFetch!: (val: Response) => void;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementationOnce(
      () =>
        new Promise<Response>((resolve) => {
          resolveFetch = resolve;
        }),
    );

    render(<AskTheMatchPanel matchId="demo" />);
    const input = screen.getByLabelText(/ask a question about this match/i);
    const submitBtn = screen.getByRole("button", { name: /^ask$/i });

    // Empty validation
    fireEvent.click(submitBtn);
    expect(screen.getByRole("alert")).toHaveTextContent(/please enter a question/i);
    expect(fetchSpy).not.toHaveBeenCalled();

    // Valid submit -> loading & disabled
    fireEvent.change(input, { target: { value: "What is the current score?" } });
    fireEvent.click(submitBtn);
    fireEvent.click(submitBtn); // duplicate click ignored
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(submitBtn).toBeDisabled();

    const xssAnswer = "DCS are 52/3 after 6.0 overs. <img src=x onerror=alert(1)>";
    await act(async () => {
      resolveFetch(
        new Response(
          JSON.stringify({
            answer: xssAnswer,
            verified: true,
            supported: true,
            evidence: {
              currentInnings: {
                battingTeam: "DCS",
                runs: 52,
                wickets: 3,
                overs: "6.0",
                runRate: 8.67,
              },
            },
          }),
          { status: 200 },
        ),
      );
    });

    await waitFor(() => {
      expect(screen.getByText(xssAnswer)).toBeInTheDocument();
      expect(screen.getByText("Verified")).toBeInTheDocument();
      expect(screen.getByText(/DCS 52\/3/i)).toBeInTheDocument();
    });
  });

  it("handles 503 unavailable and 422 validation errors honestly without fabricating answers", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Provider offline" }), { status: 503 }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Question too long." }), { status: 422 }),
      );

    render(<AskTheMatchPanel matchId="demo" />);
    const input = screen.getByLabelText(/ask a question about this match/i);
    const submitBtn = screen.getByRole("button", { name: /^ask$/i });

    fireEvent.change(input, { target: { value: "Who is batting?" } });
    fireEvent.click(submitBtn);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/no answer was fabricated/i);
    });

    fireEvent.change(input, { target: { value: "Again" } });
    fireEvent.click(submitBtn);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/question too long/i);
    });
  });

  it("renders Unavailable and Unverified badges when returned by backend", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            answer: "That information is not available in the current match records.",
            verified: true,
            supported: false,
            evidence: {},
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            answer: "I could not verify an accurate answer.",
            verified: false,
            supported: true,
            evidence: {},
          }),
          { status: 200 },
        ),
      );

    render(<AskTheMatchPanel matchId="demo" />);
    const input = screen.getByLabelText(/ask a question about this match/i);
    const submitBtn = screen.getByRole("button", { name: /^ask$/i });

    fireEvent.change(input, { target: { value: "What is the weather?" } });
    fireEvent.click(submitBtn);
    await waitFor(() => {
      expect(screen.getByText("Unavailable")).toBeInTheDocument();
    });

    fireEvent.change(input, { target: { value: "Give me a summary?" } });
    fireEvent.click(submitBtn);
    await waitFor(() => {
      expect(screen.getByText("Unverified")).toBeInTheDocument();
    });
  });
});

describe("AI Innings Summary UI (M17)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders summaries, switches innings tabs, distinguishes Template Fallback vs AI, and displays 3 highlights", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          matchId: "demo",
          summaries: [
            makeSummary({ inningsId: "inn-1", inningsNo: 1, source: "template", model: null }),
            makeSummary({
              inningsId: "inn-2",
              inningsNo: 2,
              source: "ai",
              model: "llama-3.1-8b-instant",
              cached: true,
              highlights: [
                "Coastal Falcons chased 53 to finish 54/2 in 5.2 overs.",
                "Rohan Nair smashed 30 runs off 12 balls.",
                "Winning six arrived in the 6th over.",
              ],
            }),
          ],
        }),
        { status: 200 },
      ),
    );

    render(<InningsSummaryPanel matchId="demo" cycle={10} innings={[]} />);

    await waitFor(() => {
      expect(screen.getByText("Template Fallback")).toBeInTheDocument();
      expect(screen.getByText(/Deccan Strikers finished on 52\/3/i)).toBeInTheDocument();
      expect(screen.getByText(/Arjun Rao scored 28 runs/i)).toBeInTheDocument();
      expect(screen.getByText(/Death overs produced 21 runs/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("tab", { name: /cycle 10 · inn 2/i }));
    expect(screen.getByText("AI Summary")).toBeInTheDocument();
    expect(screen.getByText("Cached")).toBeInTheDocument();
    expect(screen.getByText(/Coastal Falcons chased 53/i)).toBeInTheDocument();
  });

  it("generates summary on explicit click for a completed innings with explicit cycle", async () => {
    const bodies: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/summaries")) {
        return new Response(JSON.stringify({ matchId: "demo", summaries: [] }), { status: 200 });
      }
      if (url.endsWith("/innings/1/summary") && init?.method === "POST") {
        bodies.push(JSON.parse(String(init.body)));
        return new Response(JSON.stringify(makeSummary()), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <InningsSummaryPanel
        matchId="demo"
        cycle={10}
        innings={[
          {
            inningsNo: 1,
            status: "completed",
            battingTeam: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
            bowlingTeam: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
            totalRuns: 52,
            wickets: 3,
            legalDeliveries: 36,
            overs: "6.0",
            runRate: 8.67,
            target: null,
            strikerId: null,
            nonStrikerId: null,
            currentBowlerId: null,
            battingScorecard: [],
            bowlingScorecard: [],
            currentOverDeliveries: [],
          },
        ]}
      />,
    );

    const genBtn = await screen.findByRole("button", { name: /generate inn 1 summary/i });
    fireEvent.click(genBtn);

    await waitFor(() => {
      expect(screen.getByText("Template Fallback")).toBeInTheDocument();
    });
    expect(bodies).toEqual([{ cycle: 10 }]);
  });
});

describe("WebSocket commentary callback preserves ball-only seq cursor (M17)", () => {
  beforeEach(() => {
    MockSocket.instances = [];
    vi.stubGlobal("WebSocket", MockSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("delivers commentary events without mutating lastSeq or triggering gap detection", () => {
    const onCommentary = vi.fn();
    const onBall = vi.fn();
    const onGap = vi.fn(async () => null);

    function Harness() {
      const { lastSeq } = useMatchSocket({
        matchId: "demo",
        initialSeq: 40,
        enabled: true,
        onBallEvent: onBall,
        onGapDetected: onGap,
        onCommentaryEvent: onCommentary,
      });
      return <span data-testid="seq">{lastSeq}</span>;
    }

    render(<Harness />);
    const ws = MockSocket.instances[0];
    act(() => ws.open());
    act(() => {
      ws.emit({
        type: "commentary",
        v: 1,
        matchId: "demo",
        seq: 40,
        source: "ai",
        model: "llama-3.1-8b-instant",
        text: "Slogged over mid-wicket for six!",
        createdAt: "2026-12-24T08:00:00+00:00",
      });
    });

    expect(onCommentary).toHaveBeenCalledTimes(1);
    expect(onBall).not.toHaveBeenCalled();
    expect(onGap).not.toHaveBeenCalled();
    expect(screen.getByTestId("seq")).toHaveTextContent("40");
  });
});
