import { useCallback, useEffect, useState } from "react";

export type AppRoute =
  | { name: "home" }
  | { name: "matches" }
  | { name: "match"; matchId: string }
  | { name: "leaderboard" };

export function parseRoute(pathname: string): AppRoute {
  const cleaned = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  if (cleaned === "/matches") return { name: "matches" };
  if (cleaned === "/leaderboard") return { name: "leaderboard" };
  if (cleaned.startsWith("/matches/")) {
    const rawId = cleaned.slice("/matches/".length);
    if (rawId && !rawId.includes("/")) {
      try {
        return { name: "match", matchId: decodeURIComponent(rawId) };
      } catch {
        return { name: "matches" };
      }
    }
  }
  return { name: "home" };
}

export function routeToPath(route: AppRoute): string {
  switch (route.name) {
    case "home":
      return "/";
    case "matches":
      return "/matches";
    case "match":
      return `/matches/${encodeURIComponent(route.matchId)}`;
    case "leaderboard":
      return "/leaderboard";
  }
}

export function useAppRoute() {
  const [route, setRoute] = useState<AppRoute>(() =>
    typeof window !== "undefined" ? parseRoute(window.location.pathname) : { name: "home" },
  );

  useEffect(() => {
    const onPopState = () => {
      setRoute(parseRoute(window.location.pathname));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = useCallback((next: AppRoute | string) => {
    const target = typeof next === "string" ? parseRoute(next) : next;
    const path = routeToPath(target);
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
    }
    setRoute(target);
    window.scrollTo({ top: 0 });
  }, []);

  return { route, navigate } as const;
}
