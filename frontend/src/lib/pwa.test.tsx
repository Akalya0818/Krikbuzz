import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import manifestJson from "../../public/manifest.webmanifest?raw";
import swSource from "../../public/sw.js?raw";
import { usePwa } from "../hooks/usePwa";
import { MatchCentrePage } from "../pages/MatchCentrePage";
import type { MatchDetailResponse } from "../types/match";
import { AuthProvider } from "./auth";
import {
  clearOfflineMatchSnapshots,
  loadOfflineMatchSnapshot,
  saveOfflineMatchSnapshot,
} from "./offlineCache";

function makeMatch(id = "demo", lastSeq = 12): MatchDetailResponse {
  return {
    id,
    title: `Match ${id}`,
    status: "live",
    oversPerInnings: 6,
    teamA: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
    teamB: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
    lastSeq,
    cycle: 1,
    activeInningsNo: 1,
    innings: [
      {
        inningsNo: 1,
        status: "in_progress",
        battingTeam: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
        bowlingTeam: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
        totalRuns: 24,
        wickets: 1,
        legalDeliveries: 10,
        overs: "1.4",
        runRate: 14.4,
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

describe("PWA manifest & service worker security (M23)", () => {
  it("provides a valid installable web app manifest with Night Stadium theme and maskable icon", () => {
    const manifest = JSON.parse(manifestJson) as {
      name: string;
      short_name: string;
      start_url: string;
      scope: string;
      display: string;
      theme_color: string;
      background_color: string;
      icons: Array<{ src: string; sizes: string; type: string; purpose: string }>;
    };

    expect(manifest.name).toBe("KrikBuzz Live");
    expect(manifest.short_name).toBe("KrikBuzz");
    expect(manifest.display).toBe("standalone");
    expect(manifest.start_url).toBe("/");
    expect(manifest.scope).toBe("/");
    expect(manifest.theme_color).toBe("#070d19");
    expect(manifest.background_color).toBe("#070d19");
    expect(manifest.icons.some((i) => i.sizes === "192x192" && i.type === "image/png")).toBe(true);
    expect(manifest.icons.some((i) => i.sizes === "512x512" && i.purpose === "maskable")).toBe(true);
  });

  it("enforces strict non-sensitive caching rules in public/sw.js", () => {
    expect(swSource).toContain('req.method !== "GET"');
    expect(swSource).toContain('req.headers.has("Authorization")');
    expect(swSource).toContain('url.pathname.startsWith("/api/")');
    expect(swSource).toContain('url.pathname.startsWith("/ws")');
    expect(swSource).toContain('url.origin !== self.location.origin');
    expect(swSource).toContain('key.startsWith(CACHE_PREFIX)');
    expect(swSource).toContain('SKIP_WAITING');
  });
});

describe("Offline scorecard cache & quota safety (M23)", () => {
  beforeEach(() => {
    clearOfflineMatchSnapshots();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    clearOfflineMatchSnapshots();
  });

  it("stores public match snapshots, refuses stale downgrade, and evicts oldest beyond cap (5)", () => {
    const m1 = makeMatch("demo", 10);
    expect(saveOfflineMatchSnapshot(m1)).toEqual({ ok: true });
    expect(saveOfflineMatchSnapshot(makeMatch("demo", 5))).toEqual({ ok: true });
    expect(loadOfflineMatchSnapshot("demo")?.data.lastSeq).toBe(10);

    for (let i = 1; i <= 6; i += 1) {
      saveOfflineMatchSnapshot(makeMatch(`m-${i}`, i));
    }
    const raw = JSON.parse(window.localStorage.getItem("krikbuzz_offline_scorecards_v1") ?? "{}");
    expect(Object.keys(raw).length).toBeLessThanOrEqual(5);
    expect(JSON.stringify(raw)).not.toContain("token");
  });

  it("handles QuotaExceededError gracefully without throwing", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("Storage full", "QuotaExceededError");
    });
    expect(saveOfflineMatchSnapshot(makeMatch("demo", 1))).toEqual({
      ok: false,
      reason: "quota_exceeded",
    });
  });
});

describe("MatchCentrePage offline scorecard & reconnection (M23)", () => {
  beforeEach(() => {
    clearOfflineMatchSnapshots();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    clearOfflineMatchSnapshots();
    Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
  });

  it("renders stale cached scorecard honestly offline and revalidates when back online", async () => {
    saveOfflineMatchSnapshot(makeMatch("demo", 12));
    Object.defineProperty(navigator, "onLine", { value: false, configurable: true });

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/matches/demo") && !url.includes("/commentary") && !url.includes("/summaries") && !url.includes("/leaderboard") && !url.includes("/chat")) {
        throw new TypeError("Failed to fetch");
      }
      return new Response(JSON.stringify({}), { status: 503 });
    });

    render(
      <AuthProvider>
        <MatchCentrePage matchId="demo" onNavigate={vi.fn()} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/offline snapshot \(stale/i)).toBeInTheDocument();
      expect(screen.getByText("Match demo")).toBeInTheDocument();
      expect(screen.getByText("Disconnected")).toBeInTheDocument();
    });

    // Restore online connectivity -> automatically fetches fresh authoritative snapshot
    Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
    fetchMock.mockImplementation(async (input) => {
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
      return new Response(JSON.stringify(makeMatch("demo", 15)), { status: 200 });
    });

    act(() => {
      window.dispatchEvent(new Event("online"));
    });

    await waitFor(() => {
      expect(screen.queryByText(/offline snapshot \(stale/i)).not.toBeInTheDocument();
    });
    expect(loadOfflineMatchSnapshot("demo")?.data.lastSeq).toBe(15);
  });

  it("shows honest offline empty state when no cached scorecard exists", async () => {
    Object.defineProperty(navigator, "onLine", { value: false, configurable: true });
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    render(
      <AuthProvider>
        <MatchCentrePage matchId="uncached-match" onNavigate={vi.fn()} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/no offline scorecard is cached/i);
    });
  });
});

describe("usePwa service worker controllerchange reload handling (M23)", () => {
  const originalLocation = window.location;
  const originalSwDescriptor = Object.getOwnPropertyDescriptor(navigator, "serviceWorker");

  function setupMockServiceWorker(initialController: object | null) {
    const listeners = new Map<string, Set<EventListener>>();
    const reload = vi.fn();

    Object.defineProperty(window, "location", {
      configurable: true,
      value: {
        ...originalLocation,
        reload,
      },
    });

    const swMock = {
      controller: initialController,
      register: vi.fn().mockResolvedValue({
        waiting: null,
        addEventListener: vi.fn(),
      }),
      addEventListener: vi.fn((type: string, cb: EventListener) => {
        if (!listeners.has(type)) listeners.set(type, new Set());
        listeners.get(type)?.add(cb);
      }),
      removeEventListener: vi.fn((type: string, cb: EventListener) => {
        listeners.get(type)?.delete(cb);
      }),
    };

    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: swMock,
    });

    const dispatchControllerChange = () => {
      const event = new Event("controllerchange");
      for (const cb of listeners.get("controllerchange") ?? []) {
        cb(event);
      }
    };

    return { reload, swMock, dispatchControllerChange };
  }

  beforeEach(() => {
    vi.stubEnv("MODE", "production");
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    Object.defineProperty(window, "location", {
      configurable: true,
      value: originalLocation,
    });
    if (originalSwDescriptor) {
      Object.defineProperty(navigator, "serviceWorker", originalSwDescriptor);
    } else {
      Reflect.deleteProperty(navigator, "serviceWorker");
    }
  });

  it("does not reload on first-visit controller acquisition, then reloads exactly once on a subsequent update", () => {
    const { reload, swMock, dispatchControllerChange } = setupMockServiceWorker(null);

    const { unmount } = renderHook(() => usePwa());

    act(() => {
      dispatchControllerChange();
    });
    expect(reload).not.toHaveBeenCalled();

    act(() => {
      dispatchControllerChange();
      dispatchControllerChange();
    });
    expect(reload).toHaveBeenCalledTimes(1);

    unmount();
    expect(swMock.removeEventListener).toHaveBeenCalledWith(
      "controllerchange",
      expect.any(Function),
    );
  });

  it("reloads exactly once when an already-controlled page receives a service-worker update", () => {
    const { reload, swMock, dispatchControllerChange } = setupMockServiceWorker({});

    const { unmount } = renderHook(() => usePwa());

    act(() => {
      dispatchControllerChange();
      dispatchControllerChange();
    });
    expect(reload).toHaveBeenCalledTimes(1);

    unmount();
    expect(swMock.removeEventListener).toHaveBeenCalledWith(
      "controllerchange",
      expect.any(Function),
    );
  });
});
