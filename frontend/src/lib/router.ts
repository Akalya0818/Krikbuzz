import { useCallback, useEffect, useState } from "react";

export type AppRoute = "/" | "/matches" | "/leaderboard";

const KNOWN_ROUTES: readonly AppRoute[] = ["/", "/matches", "/leaderboard"];

export function normalizeRoute(pathname: string): AppRoute {
  const cleaned = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  if ((KNOWN_ROUTES as readonly string[]).includes(cleaned)) {
    return cleaned as AppRoute;
  }
  return "/";
}

export function useAppRoute() {
  const [route, setRoute] = useState<AppRoute>(() =>
    typeof window !== "undefined" ? normalizeRoute(window.location.pathname) : "/",
  );

  useEffect(() => {
    const onPopState = () => {
      setRoute(normalizeRoute(window.location.pathname));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = useCallback((next: AppRoute) => {
    if (window.location.pathname !== next) {
      window.history.pushState({}, "", next);
    }
    setRoute(next);
    window.scrollTo({ top: 0 });
  }, []);

  return { route, navigate } as const;
}
