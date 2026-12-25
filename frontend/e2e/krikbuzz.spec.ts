import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const VIEWPORTS = [
  { width: 360, height: 800, label: "360-mobile" },
  { width: 390, height: 844, label: "390-mobile" },
  { width: 768, height: 1024, label: "768-tablet" },
  { width: 1024, height: 768, label: "1024-desktop-sm" },
  { width: 1440, height: 900, label: "1440-desktop" },
  { width: 1920, height: 1080, label: "1920-desktop-wide" },
] as const;

const SCREENSHOT_DIR = join(process.cwd(), "test-results", "viewports");
mkdirSync(SCREENSHOT_DIR, { recursive: true });

const LIVE_MODE = process.env.E2E_LIVE_BACKEND === "true";

// Deterministic fixtures used when running against Playwright route mocks (non-live mode).
const MATCH_FIXTURE = {
  id: "demo",
  title: "Deccan Strikers vs Coastal Falcons",
  status: "live",
  oversPerInnings: 6,
  teamA: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
  teamB: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
  lastSeq: 12,
  cycle: 10,
  activeInningsNo: 2,
  innings: [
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
      battingScorecard: [
        {
          playerId: "p1",
          name: "Arjun Rao",
          battingOrder: 1,
          runs: 28,
          balls: 15,
          fours: 3,
          sixes: 1,
          strikeRate: 186.7,
          isOut: true,
          dismissalType: "caught",
        },
      ],
      bowlingScorecard: [
        {
          playerId: "b1",
          name: "Kabir Sen",
          legalBalls: 12,
          overs: "2.0",
          runsConceded: 14,
          wickets: 2,
        },
      ],
      currentOverDeliveries: [],
    },
    {
      inningsNo: 2,
      status: "in_progress",
      battingTeam: { id: "t2", name: "Coastal Falcons", shortCode: "CSF" },
      bowlingTeam: { id: "t1", name: "Deccan Strikers", shortCode: "DCS" },
      totalRuns: 18,
      wickets: 1,
      legalDeliveries: 6,
      overs: "1.0",
      runRate: 18.0,
      target: 53,
      strikerId: "p2",
      nonStrikerId: "p3",
      currentBowlerId: "b2",
      battingScorecard: [
        {
          playerId: "p2",
          name: "Rohan Nair",
          battingOrder: 1,
          runs: 12,
          balls: 4,
          fours: 2,
          sixes: 0,
          strikeRate: 300.0,
          isOut: false,
          dismissalType: null,
        },
      ],
      bowlingScorecard: [
        {
          playerId: "b2",
          name: "Vikram Das",
          legalBalls: 6,
          overs: "1.0",
          runsConceded: 18,
          wickets: 1,
        },
      ],
      currentOverDeliveries: [],
    },
  ],
  latestCompletedCycle: null,
};

async function installContractMocks(page: Page) {
  let authed = false;
  const predictions: unknown[] = [];
  const chatMessages = [
    {
      id: "chat-seed-1",
      matchId: "demo",
      userId: "u-seed",
      name: "Meera",
      text: "Great start to the chase!",
      createdAt: "2026-12-24T08:00:00+00:00",
    },
  ];

  // Mock WebSocket cleanly so live badge turns Stream Connected without network flakiness.
  await page.addInitScript(() => {
    class MockWS {
      static CONNECTING = 0;
      static OPEN = 1;
      static CLOSING = 2;
      static CLOSED = 3;
      readyState = 0;
      onopen: (() => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onclose: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(_url: string) {
        setTimeout(() => {
          this.readyState = 1;
          this.onopen?.();
        }, 50);
      }
      send() {}
      close() {
        this.readyState = 3;
      }
    }
    (window as unknown as { WebSocket: typeof MockWS }).WebSocket = MockWS;
  });

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    const method = req.method();

    if (path === "/api/health") {
      return route.fulfill({ json: { status: "ok" } });
    }
    if (path === "/api/auth/signup" && method === "POST") {
      authed = true;
      return route.fulfill({
        json: {
          token: "e2e-mock-jwt-token",
          user: { id: "u-e2e", email: "e2e@example.com", name: "E2E Fan", role: "fan" },
        },
      });
    }
    if (path === "/api/auth/me") {
      if (!authed && !req.headers().authorization) {
        return route.fulfill({ status: 401, json: { detail: "Unauthorized" } });
      }
      return route.fulfill({
        json: { id: "u-e2e", email: "e2e@example.com", name: "E2E Fan", role: "fan" },
      });
    }
    if (path === "/api/matches" && method === "GET") {
      return route.fulfill({
        json: {
          matches: [
            {
              id: "demo",
              title: MATCH_FIXTURE.title,
              status: "live",
              oversPerInnings: 6,
              teamA: MATCH_FIXTURE.teamA,
              teamB: MATCH_FIXTURE.teamB,
              cycle: 10,
              innings: 2,
              lastSeq: 12,
              battingTeam: "CSF",
              bowlingTeam: "DCS",
              scoreboard: {
                runs: 18,
                wickets: 1,
                legalDeliveries: 6,
                overs: "1.0",
                runRate: 18.0,
                target: 53,
              },
            },
          ],
        },
      });
    }
    if (path === "/api/matches/demo" && method === "GET") {
      return route.fulfill({ json: MATCH_FIXTURE });
    }
    if (path === "/api/matches/demo/leaderboard") {
      return route.fulfill({
        json: {
          matchId: "demo",
          rankingMode: "sequential_tiebreak",
          entries: [
            {
              rank: 1,
              userId: "u-e2e",
              name: "E2E Fan",
              totalPoints: 13,
              exactHits: 1,
              adjacentHits: 1,
              settledCount: 2,
              cyclePoints: { "10": 13 },
              lastSettledAt: "2026-12-24T08:01:00+00:00",
            },
          ],
        },
      });
    }
    if (path === "/api/matches/demo/predictions/me") {
      return route.fulfill({ json: { predictions } });
    }
    if (path === "/api/matches/demo/predictions" && method === "POST") {
      const body = JSON.parse(req.postData() ?? "{}");
      const created = {
        id: "pred-e2e-1",
        matchId: "demo",
        cycle: body.cycle,
        innings: body.innings,
        over: body.over,
        bucket: body.bucket,
        status: "pending",
        actualRuns: null,
        actualBucket: null,
        points: null,
        createdAt: "2026-12-24T08:02:00+00:00",
        settledAt: null,
      };
      predictions.unshift(created);
      return route.fulfill({ status: 201, json: created });
    }
    if (path === "/api/matches/demo/chat" && method === "GET") {
      return route.fulfill({ json: { matchId: "demo", messages: chatMessages } });
    }
    if (path === "/api/matches/demo/chat" && method === "POST") {
      return route.fulfill({
        status: 503,
        json: { detail: "AI moderation temporarily unavailable." },
      });
    }
    if (path === "/api/matches/demo/commentary") {
      return route.fulfill({
        json: {
          matchId: "demo",
          commentary: [
            {
              seq: 11,
              text: "0.5: Driven through cover for four.",
              source: "template",
              model: null,
              createdAt: "2026-12-24T08:00:10+00:00",
              updatedAt: "2026-12-24T08:00:10+00:00",
            },
            {
              seq: 12,
              text: "1.0: Crisp single to finish the over.",
              source: "ai",
              model: "test-model",
              createdAt: "2026-12-24T08:00:12+00:00",
              updatedAt: "2026-12-24T08:00:12+00:00",
            },
          ],
        },
      });
    }
    if (path === "/api/matches/demo/ask" && method === "POST") {
      return route.fulfill({
        status: 503,
        json: { detail: "LLM provider not configured." },
      });
    }
    if (path === "/api/matches/demo/summaries") {
      return route.fulfill({
        json: {
          matchId: "demo",
          summaries: [
            {
              matchId: "demo",
              cycle: 10,
              inningsNo: 1,
              inningsId: "inn-1",
              highlights: [
                "Deccan Strikers finished on 52/3 in 6.0 overs (RR 8.67).",
                "Arjun Rao scored 28 runs off 15 balls; Kabir Sen took 2 wickets for 14 runs in 2.0 overs.",
                "Consistent boundary hitting lifted the final run rate.",
              ],
              source: "template",
              model: null,
              cached: true,
              fallbackReason: "provider_unavailable",
              createdAt: "2026-12-24T08:00:00+00:00",
              overview: {
                battingTeam: "Deccan Strikers",
                totalRuns: 52,
                wickets: 3,
                overs: "6.0",
                runRate: 8.67,
                extras: 3,
                fours: 5,
                sixes: 2,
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
                },
              },
              turningPoints: [],
              assessment: "Deccan Strikers completed their innings at 52/3 in 6.0 overs.",
            },
          ],
        },
      });
    }
    return route.fulfill({ status: 404, json: { detail: "Not found" } });
  });
}

test.describe("Krikbuzz Live — Core E2E Journeys A–F (M19)", () => {
  test("Journeys A–F: navigation, auth, match centre, predictions, leaderboard, chat, and AI", async ({
    page,
  }) => {
    if (!LIVE_MODE) {
      await installContractMocks(page);
    }

    // Journey A: Home & navigation
    await page.goto("/", { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { level: 1 })).toContainText(/every ball\. every prediction\. live\./i);
    await expect(page.getByText("Live", { exact: true }).first()).toBeVisible();

    // Journey B: Auth modal signup + authenticated header + sign out + sign back in
    await page.getByRole("button", { name: /^sign in$/i }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await dialog.getByRole("tab", { name: /create account/i }).click();
    await dialog.getByLabel(/display name/i).fill("E2E Fan");
    await dialog.getByLabel(/email address/i).fill(`m19-e2e-${Date.now()}@example.com`);
    await dialog.getByLabel(/password/i).fill("E2eStrongPass!2026");
    await dialog.getByRole("button", { name: /^create account$/i }).click();
    await expect(dialog).not.toBeVisible();
    await expect(page.getByRole("button", { name: /sign out/i })).toBeVisible();

    // Journey C: Matches list -> Match Centre
    await page.locator('a[href="/matches"]').first().click();
    await expect(page.getByRole("heading", { name: /deccan strikers vs coastal falcons/i })).toBeVisible();
    await page.getByRole("button", { name: /open match centre/i }).first().click();
    await expect(page.getByText("Stream Connected")).toBeVisible();
    await expect(page.getByText(/batting scorecard/i)).toBeVisible();
    await expect(page.getByText(/bowling scorecard/i)).toBeVisible();

    // Journey D: Prediction submit + Leaderboard
    await page.getByRole("radio", { name: /6–10 runs/i }).click();
    await page.getByRole("button", { name: /lock prediction/i }).click();
    await expect(page.getByText(/prediction saved/i)).toBeVisible();
    await expect(page.getByRole("heading", { name: /match leaderboard/i })).toBeVisible();

    // Journey E: Fan chat history + honest fail-closed moderation 503
    const chatBox = page.getByPlaceholder(/share a reaction/i);
    await chatBox.fill("Great over!");
    await page.getByRole("button", { name: /^send$/i }).click();
    await expect(page.getByText(/temporarily unavailable/i)).toBeVisible();

    // Journey F: AI Commentary, Ask the Match 503 honest error, and Innings Summary
    await expect(page.getByRole("heading", { name: /ai live commentary/i })).toBeVisible();
    await page.getByLabel(/ask a question about this match/i).fill("What is the score?");
    await page.getByRole("button", { name: /^ask$/i }).click();
    await expect(page.getByText(/temporarily unavailable/i).first()).toBeVisible();
    await expect(page.getByRole("heading", { name: /ai innings summary/i })).toBeVisible();

    // Navigate to Leaderboard page
    await page.locator('a[href="/leaderboard"]').first().click();
    await expect(page.getByRole("heading", { name: /standings · demo/i })).toBeVisible();
  });

  for (const vp of VIEWPORTS) {
    test(`Viewport ${vp.label} (${vp.width}x${vp.height}): zero horizontal overflow and usable layout`, async ({
      page,
    }) => {
      if (!LIVE_MODE) {
        await installContractMocks(page);
      }
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/matches/demo", { waitUntil: "domcontentloaded" });
      await expect(
        page.getByRole("heading", { name: /deccan strikers vs coastal falcons/i }),
      ).toBeVisible();
      await expect(page.getByRole("heading", { name: /ai innings summary/i })).toBeVisible();

      const overflow = await page.evaluate(() => {
        return {
          scrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
        };
      });
      expect(
        overflow.scrollWidth,
        `Horizontal overflow at ${vp.width}px: scrollWidth=${overflow.scrollWidth} > innerWidth=${overflow.innerWidth}`,
      ).toBeLessThanOrEqual(overflow.innerWidth + 1);

      await page.screenshot({
        path: join(SCREENSHOT_DIR, `match-centre-${vp.label}.png`),
        fullPage: false,
      });

      // Mobile nav check on narrow viewports
      if (vp.width < 768) {
        const menuBtn = page.getByRole("button", { name: /open navigation menu/i });
        await expect(menuBtn).toBeVisible();
        await menuBtn.click();
        await expect(page.getByRole("navigation", { name: /mobile navigation/i })).toBeVisible();
        await page.keyboard.press("Escape");
      }

      // Auth modal viewport fit check on narrow/desktop extremes
      if (vp.width === 360 || vp.width === 1440) {
        const signInBtn =
          vp.width < 640
            ? (await page.getByRole("button", { name: /open navigation menu/i }).click(),
              page.getByRole("button", { name: /^sign in$/i }))
            : page.getByRole("button", { name: /^sign in$/i });
        await signInBtn.click();
        const dialog = page.getByRole("dialog");
        await expect(dialog).toBeVisible();
        const box = await dialog.boundingBox();
        expect(box).not.toBeNull();
        expect(box!.x).toBeGreaterThanOrEqual(0);
        expect(box!.x + box!.width).toBeLessThanOrEqual(vp.width + 1);
        await page.screenshot({
          path: join(SCREENSHOT_DIR, `auth-modal-${vp.label}.png`),
          fullPage: false,
        });
        await page.keyboard.press("Escape");
        await expect(dialog).not.toBeVisible();
      }
    });
  }
});
