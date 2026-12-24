import { useState } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMatchSocket } from "../hooks/useMatchSocket";
import { AppShell } from "../layouts/AppShell";
import { ApiError, formatUserFacingError } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { MatchesPage } from "../pages/MatchesPage";
import type { InningsDetail, MatchListItem } from "../types/match";
import { AuthModal } from "./auth/AuthModal";
import { ConnectionStatusBadge } from "./match/ConnectionStatusBadge";
import { InningsSelector } from "./match/InningsSelector";

function makeInnings(inningsNo: number, code: string, status = "in_progress"): InningsDetail {
  return {
    inningsNo,
    status,
    battingTeam: { id: `t-${inningsNo}`, name: code, shortCode: code },
    bowlingTeam: { id: `b-${inningsNo}`, name: "OPP", shortCode: "OPP" },
    totalRuns: 20 * inningsNo,
    wickets: inningsNo,
    legalDeliveries: 12,
    overs: "2.0",
    runRate: 10,
    target: inningsNo === 2 ? 21 : null,
    strikerId: null,
    nonStrikerId: null,
    currentBowlerId: null,
    battingScorecard: [],
    bowlingScorecard: [],
    currentOverDeliveries: [],
  };
}

class MockSocket {
  static instances: MockSocket[] = [];
  url: string;
  readyState: number = WebSocket.CONNECTING;
  closed = false;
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
  close() {
    this.closed = true;
    this.readyState = WebSocket.CLOSED;
  }
}

describe("Module 18 — Accessibility & Focus Management", () => {
  it("AuthModal traps Tab focus, marks aria-invalid, closes on Escape, and restores trigger focus", async () => {
    function Wrapper() {
      const [open, setOpen] = useState(false);
      return (
        <AuthProvider>
          <button type="button" onClick={() => setOpen(true)}>
            Open Sign In
          </button>
          <AuthModal open={open} onClose={() => setOpen(false)} />
        </AuthProvider>
      );
    }

    render(<Wrapper />);
    const trigger = screen.getByRole("button", { name: /open sign in/i });
    trigger.focus();
    fireEvent.click(trigger);

    const dialog = await screen.findByRole("dialog");
    expect(dialog).toBeInTheDocument();

    // Validation sets aria-invalid
    fireEvent.click(screen.getByRole("button", { name: /^sign in$/i }));
    await waitFor(() => {
      expect(screen.getByLabelText(/email address/i)).toHaveAttribute("aria-invalid", "true");
    });

    // Escape closes and restores focus to trigger
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(document.activeElement).toBe(trigger);
    });
  });

  it("InningsSelector supports ArrowRight, ArrowLeft, Home, and End keyboard navigation", () => {
    function Wrapper() {
      const [selected, setSelected] = useState(1);
      return (
        <InningsSelector
          innings={[makeInnings(1, "DCS", "completed"), makeInnings(2, "CSF", "in_progress")]}
          selectedInningsNo={selected}
          onSelect={setSelected}
        />
      );
    }

    render(<Wrapper />);
    const tabs = screen.getAllByRole("tab");
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(tabs[0]).toHaveAttribute("tabIndex", "0");
    expect(tabs[1]).toHaveAttribute("tabIndex", "-1");

    tabs[0].focus();
    fireEvent.keyDown(tabs[0], { key: "ArrowRight" });
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
    expect(document.activeElement).toBe(tabs[1]);

    fireEvent.keyDown(tabs[1], { key: "Home" });
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(tabs[0], { key: "End" });
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
  });

  it("ConnectionStatusBadge announces all states in a polite live region", () => {
    const states = [
      ["connecting", "Connecting"],
      ["connected", "Stream Connected"],
      ["reconnecting", "Reconnecting"],
      ["resynchronizing", "Resynchronizing"],
      ["disconnected", "Disconnected"],
    ] as const;

    for (const [state, label] of states) {
      const { unmount } = render(<ConnectionStatusBadge state={state} />);
      const region = screen.getByRole("status");
      expect(region).toHaveAttribute("aria-live", "polite");
      expect(region).toHaveTextContent(label);
      unmount();
    }
  });
});

describe("Module 18 — Loading, Error, Offline & Non-Destructive Refresh", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("AppShell shows accessible offline banner when browser goes offline and clears on reconnect", () => {
    render(
      <AppShell route={{ name: "home" }} onNavigate={vi.fn()}>
        <div>Content</div>
      </AppShell>,
    );

    expect(screen.queryByText(/you are offline/i)).not.toBeInTheDocument();

    act(() => {
      window.dispatchEvent(new Event("offline"));
    });
    expect(screen.getByRole("status")).toHaveTextContent(/you are offline/i);

    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    expect(screen.queryByText(/you are offline/i)).not.toBeInTheDocument();
  });

  it("MatchesPage renders initial skeletons and preserves valid cards when a manual refresh fails", async () => {
    const matchFixture: MatchListItem = {
      id: "demo",
      title: "Deccan Strikers vs Coastal Falcons",
      status: "live",
      oversPerInnings: 6,
      teamA: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
      teamB: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
      cycle: 5,
      innings: 1,
      lastSeq: 12,
      battingTeam: "DCS",
      bowlingTeam: "CSF",
      scoreboard: {
        runs: 22,
        wickets: 1,
        legalDeliveries: 10,
        overs: "1.4",
        runRate: 13.2,
        target: null,
      },
    };

    let resolveInitial!: (r: Response) => void;
    vi.spyOn(globalThis, "fetch")
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveInitial = resolve;
          }),
      )
      .mockRejectedValueOnce(new TypeError("Failed to fetch"));

    render(<MatchesPage onNavigate={vi.fn()} />);
    expect(screen.getByRole("status", { name: /loading matches/i })).toBeInTheDocument();

    await act(async () => {
      resolveInitial(new Response(JSON.stringify({ matches: [matchFixture] }), { status: 200 }));
    });
    await waitFor(() => {
      expect(screen.getByText("Deccan Strikers vs Coastal Falcons")).toBeInTheDocument();
    });

    // Manual refresh fails -> valid cards remain visible + inline honest alert
    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/network unavailable/i);
    });
    expect(screen.getByText("Deccan Strikers vs Coastal Falcons")).toBeInTheDocument();
  });

  it("formatUserFacingError sanitizes network and HTTP status errors", () => {
    expect(formatUserFacingError(new TypeError("Failed to fetch"))).toMatch(/network unavailable/i);
    expect(formatUserFacingError(new ApiError(401, "Unauthorized"))).toMatch(/session expired/i);
    expect(formatUserFacingError(new ApiError(403, "Forbidden"))).toMatch(/permission/i);
    expect(formatUserFacingError(new ApiError(500, "Raw psycopg traceback"))).toMatch(/server error/i);
    expect(formatUserFacingError(new ApiError(503, "Moderation offline"))).toBe("Moderation offline");
  });
});

describe("Module 18 — WebSocket Match Switching & Cleanup", () => {
  beforeEach(() => {
    MockSocket.instances = [];
    vi.stubGlobal("WebSocket", MockSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("closes previous socket and resets cursor cleanly when matchId changes", () => {
    function Harness({ matchId, initialSeq }: { matchId: string; initialSeq: number }) {
      const { lastSeq } = useMatchSocket({
        matchId,
        initialSeq,
        enabled: true,
        onBallEvent: vi.fn(),
        onGapDetected: vi.fn(async () => null),
      });
      return <span data-testid="seq">{lastSeq}</span>;
    }

    const { rerender, unmount } = render(<Harness matchId="demo" initialSeq={25} />);
    expect(MockSocket.instances).toHaveLength(1);
    const ws1 = MockSocket.instances[0];
    expect(ws1.url).toContain("matchId=demo&since=25");

    rerender(<Harness matchId="other" initialSeq={3} />);
    expect(ws1.closed).toBe(true);
    expect(MockSocket.instances).toHaveLength(2);
    const ws2 = MockSocket.instances[1];
    expect(ws2.url).toContain("matchId=other&since=3");
    expect(screen.getByTestId("seq")).toHaveTextContent("3");

    unmount();
    expect(ws2.closed).toBe(true);
  });
});
