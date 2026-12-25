import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import swSource from "../../../public/sw.js?raw";
import { AuthProvider } from "../../lib/auth";
import { NotificationSettingsCard } from "./NotificationSettingsCard";

describe("Match Alerts / Web Push UI (M24)", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("shows honest Coming Soon state with no Enable button when server push is disabled", async () => {
    const reqPerm = vi.fn(async () => "granted" as NotificationPermission);
    vi.stubGlobal("Notification", { permission: "default", requestPermission: reqPerm });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ enabled: false, vapidPublicKey: null }), { status: 200 }),
    );

    render(
      <AuthProvider>
        <NotificationSettingsCard matchId="demo" onOpenAuth={vi.fn()} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Coming Soon")).toBeInTheDocument();
    });
    expect(screen.getByText(/notifications coming soon/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /enable match alerts/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/server push disabled/i)).not.toBeInTheDocument();
    expect(reqPerm).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("shows sign-in CTA for anonymous users when server push is enabled and never requests permission on mount", async () => {
    const reqPerm = vi.fn(async () => "granted" as NotificationPermission);
    vi.stubGlobal("Notification", { permission: "default", requestPermission: reqPerm });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ enabled: true, vapidPublicKey: "BPUB" }), { status: 200 }),
    );

    const onOpenAuth = vi.fn();
    render(
      <AuthProvider>
        <NotificationSettingsCard matchId="demo" onOpenAuth={onOpenAuth} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /sign in for alerts/i })).toBeInTheDocument();
    });
    expect(reqPerm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /sign in for alerts/i }));
    expect(onOpenAuth).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });

  it("disables enable button when permission is denied and saves server-side preferences", async () => {
    window.localStorage.setItem("krikbuzz_auth_token", "test-jwt");
    vi.stubGlobal("Notification", {
      permission: "denied",
      requestPermission: vi.fn(),
    });
    const updatedBodies: unknown[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/auth/me")) {
        return new Response(
          JSON.stringify({ id: "u1", email: "fan@example.com", name: "Aarav", role: "fan" }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/push/config")) {
        return new Response(JSON.stringify({ enabled: true, vapidPublicKey: "BPUB" }), {
          status: 200,
        });
      }
      if (url.endsWith("/api/push/subscriptions")) {
        return new Response(JSON.stringify({ subscriptions: [] }), { status: 200 });
      }
      if (url.endsWith("/api/push/preferences") && init?.method === "PUT") {
        const body = JSON.parse(String(init.body));
        updatedBodies.push(body);
        return new Response(JSON.stringify(body), { status: 200 });
      }
      if (url.endsWith("/api/push/preferences")) {
        return new Response(
          JSON.stringify({
            enabled: true,
            wickets: true,
            inningsComplete: true,
            matchComplete: true,
            mutedMatches: [],
          }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <AuthProvider>
        <NotificationSettingsCard matchId="demo" onOpenAuth={vi.fn()} />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /enable match alerts/i })).toBeDisabled();
    });

    fireEvent.click(screen.getByLabelText(/mute alerts for this match/i));
    await waitFor(() => {
      expect(updatedBodies).toHaveLength(1);
    });
    expect((updatedBodies[0] as { mutedMatches: string[] }).mutedMatches).toEqual(["demo"]);
    vi.unstubAllGlobals();
  });

  it("enforces safe same-origin match navigation inside public/sw.js push handlers", () => {
    expect(swSource).toContain('addEventListener("push"');
    expect(swSource).toContain('addEventListener("notificationclick"');
    expect(swSource).toContain("SAFE_MATCH_ID_RE");
    expect(swSource).toContain("self.location.origin");
    // Preserve M23 offline allowlist intact
    expect(swSource).toContain('url.pathname.startsWith("/api/")');
    expect(swSource).toContain('req.headers.has("Authorization")');
  });
});
