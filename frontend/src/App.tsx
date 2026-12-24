import { useCallback, useEffect, useState } from "react";
import { Badge } from "./components/ui/Badge";
import { CheckCircleIcon, ClockIcon } from "./components/ui/Icons";
import { AppShell } from "./layouts/AppShell";
import { clientEnv } from "./lib/env";
import { useAppRoute } from "./lib/router";
import { HomePage, type HealthState } from "./pages/HomePage";
import { LeaderboardPage } from "./pages/LeaderboardPage";
import { MatchCentrePage } from "./pages/MatchCentrePage";
import { MatchesPage } from "./pages/MatchesPage";

export function App() {
  const { route, navigate } = useAppRoute();
  const [health, setHealth] = useState<HealthState>({ status: "checking" });
  const [attempt, setAttempt] = useState(0);

  const retryHealth = useCallback(() => {
    setHealth({ status: "checking" });
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    async function checkHealth() {
      try {
        const res = await fetch(`${clientEnv.apiUrl}/api/health`, {
          signal: controller.signal,
        });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        const data: unknown = await res.json();
        if (
          typeof data === "object" &&
          data !== null &&
          "status" in data &&
          (data as { status: unknown }).status === "ok"
        ) {
          setHealth({ status: "ok" });
        } else {
          setHealth({ status: "error", message: "Unexpected health payload" });
        }
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setHealth({
            status: "error",
            message: err instanceof Error ? err.message : "Backend unreachable",
          });
        }
      }
    }

    void checkHealth();
    return () => controller.abort();
  }, [attempt]);

  const statusChip =
    health.status === "ok" ? (
      <Badge variant="success" icon={<CheckCircleIcon className="h-3.5 w-3.5" />}>
        API Online
      </Badge>
    ) : health.status === "checking" ? (
      <Badge variant="warning" icon={<ClockIcon className="h-3.5 w-3.5" />}>
        Connecting
      </Badge>
    ) : (
      <Badge variant="error">API Offline</Badge>
    );

  return (
    <AppShell route={route} onNavigate={navigate} statusSlot={statusChip}>
      {route.name === "home" && (
        <HomePage health={health} onRetryHealth={retryHealth} onNavigate={navigate} />
      )}
      {route.name === "matches" && <MatchesPage onNavigate={navigate} />}
      {route.name === "match" && (
        <MatchCentrePage key={route.matchId} matchId={route.matchId} onNavigate={navigate} />
      )}
      {route.name === "leaderboard" && <LeaderboardPage onNavigate={navigate} />}
    </AppShell>
  );
}

export default App;
