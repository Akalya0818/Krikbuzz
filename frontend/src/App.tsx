import { useCallback, useEffect, useState } from "react";
import { AuthModal } from "./components/auth/AuthModal";
import { Badge } from "./components/ui/Badge";
import { Button } from "./components/ui/Button";
import { CheckCircleIcon, ClockIcon } from "./components/ui/Icons";
import { AppShell } from "./layouts/AppShell";
import { AuthProvider, useAuth } from "./lib/auth";
import { clientEnv } from "./lib/env";
import { useAppRoute } from "./lib/router";
import { HomePage, type HealthState } from "./pages/HomePage";
import { LeaderboardPage } from "./pages/LeaderboardPage";
import { MatchCentrePage } from "./pages/MatchCentrePage";
import { MatchesPage } from "./pages/MatchesPage";

function AppContent() {
  const { route, navigate } = useAppRoute();
  const { user, logout } = useAuth();
  const [health, setHealth] = useState<HealthState>({ status: "checking" });
  const [attempt, setAttempt] = useState(0);
  const [authModalOpen, setAuthModalOpen] = useState(false);

  const retryHealth = useCallback(() => {
    setHealth({ status: "checking" });
    setAttempt((n) => n + 1);
  }, []);

  const openAuthModal = useCallback(() => {
    setAuthModalOpen(true);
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

  const authSlot = user ? (
    <div className="flex items-center gap-2">
      <span className="max-w-[9rem] truncate text-[var(--kb-text-xs)] font-medium text-[var(--kb-text-secondary)]">
        {user.name}
      </span>
      <Button variant="ghost" size="sm" onClick={logout}>
        Sign out
      </Button>
    </div>
  ) : (
    <Button variant="outline" size="sm" onClick={openAuthModal}>
      Sign in
    </Button>
  );

  return (
    <>
      <AppShell route={route} onNavigate={navigate} statusSlot={statusChip} authSlot={authSlot}>
        {route.name === "home" && (
          <HomePage health={health} onRetryHealth={retryHealth} onNavigate={navigate} />
        )}
        {route.name === "matches" && <MatchesPage onNavigate={navigate} />}
        {route.name === "match" && (
          <MatchCentrePage
            key={route.matchId}
            matchId={route.matchId}
            onNavigate={navigate}
            onOpenAuth={openAuthModal}
          />
        )}
        {route.name === "leaderboard" && <LeaderboardPage onNavigate={navigate} />}
      </AppShell>

      <AuthModal open={authModalOpen} onClose={() => setAuthModalOpen(false)} />
    </>
  );
}

export function App() {
  return (
    <AuthProvider>
      <AppContent />
    </AuthProvider>
  );
}

export default App;
