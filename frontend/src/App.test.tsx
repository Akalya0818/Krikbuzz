import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

describe("App shell and routing", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/");
    window.scrollTo = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("displays Live status when health succeeds and shows featured match spotlight", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return new Response(JSON.stringify({ status: "ok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/matches")) {
        return new Response(JSON.stringify({ matches: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response("Not found", { status: 404 });
    });

    render(<App />);
    expect(
      screen.getByRole("heading", { level: 1, name: /every ball\. every prediction\. live\./i }),
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Live")).toBeInTheDocument();
      expect(screen.getByText(/ball-by-ball live/i)).toBeInTheDocument();
    });
  });

  it("shows error state and retries when health check fails", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValueOnce(new Error("Network down"))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "ok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ matches: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(screen.getByText(/connection unavailable/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /retry connection/i }));

    await waitFor(() => {
      expect(screen.getByText("Live")).toBeInTheDocument();
    });
    const healthCalls = fetchSpy.mock.calls.filter(([u]) => String(u).endsWith("/api/health"));
    expect(healthCalls).toHaveLength(2);
  });

  it("navigates between Home, Matches, and Leaderboard with aria-current", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
      }
      if (url.endsWith("/api/matches")) {
        return new Response(JSON.stringify({ matches: [] }), { status: 200 });
      }
      if (url.includes("/leaderboard")) {
        return new Response(
          JSON.stringify({ matchId: "demo", rankingMode: "sequential_tiebreak", entries: [] }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Live")).toBeInTheDocument();
    });
    const nav = screen.getByRole("navigation", { name: /primary navigation/i });
    const homeLink = nav.querySelector('a[href="/"]');
    expect(homeLink).toHaveAttribute("aria-current", "page");

    fireEvent.click(nav.querySelector('a[href="/matches"]')!);
    expect(window.location.pathname).toBe("/matches");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /no matches available/i })).toBeVisible();
    });
    expect(nav.querySelector('a[href="/matches"]')).toHaveAttribute("aria-current", "page");

    fireEvent.click(nav.querySelector('a[href="/leaderboard"]')!);
    expect(window.location.pathname).toBe("/leaderboard");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /standings · demo/i })).toBeVisible();
    });
  });

  it("toggles mobile menu with aria-expanded and closes on Escape", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
      }
      if (url.endsWith("/api/matches")) {
        return new Response(JSON.stringify({ matches: [] }), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Live")).toBeInTheDocument();
    });
    const toggle = screen.getByRole("button", { name: /open navigation menu/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("navigation", { name: /mobile navigation/i })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("navigation", { name: /mobile navigation/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /open navigation menu/i })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });
});
