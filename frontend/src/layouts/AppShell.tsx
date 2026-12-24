import { useEffect, useState, type ReactNode } from "react";
import { PageContainer } from "../components/layout/PageContainer";
import { BrandMark } from "../components/navigation/BrandMark";
import { NavItem } from "../components/navigation/NavItem";
import { IconButton } from "../components/ui/IconButton";
import { AlertIcon, CloseIcon, HomeIcon, MatchesIcon, MenuIcon, TrophyIcon } from "../components/ui/Icons";
import { useOnlineStatus } from "../hooks/useOnlineStatus";
import type { AppRoute } from "../lib/router";

export interface AppShellProps {
  route: AppRoute;
  onNavigate: (route: AppRoute) => void;
  statusSlot?: ReactNode;
  authSlot?: ReactNode;
  children: ReactNode;
}

const NAV_ITEMS: ReadonlyArray<{ target: AppRoute; label: string; icon: ReactNode }> = [
  { target: { name: "home" }, label: "Home", icon: <HomeIcon className="h-4 w-4" /> },
  { target: { name: "matches" }, label: "Matches", icon: <MatchesIcon className="h-4 w-4" /> },
  {
    target: { name: "leaderboard" },
    label: "Leaderboard",
    icon: <TrophyIcon className="h-4 w-4" />,
  },
];

function isNavActive(current: AppRoute, item: AppRoute): boolean {
  if (item.name === "matches") return current.name === "matches" || current.name === "match";
  return current.name === item.name;
}

export function AppShell({ route, onNavigate, statusSlot, authSlot, children }: AppShellProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const isOnline = useOnlineStatus();

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileMenuOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileMenuOpen]);

  const handleNavigate = (next: AppRoute) => {
    setMobileMenuOpen(false);
    onNavigate(next);
  };

  return (
    <div className="flex min-h-screen flex-col bg-[var(--kb-bg-primary)] text-[var(--kb-text-primary)]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-[var(--kb-radius-sm)] focus:bg-[var(--kb-accent-primary)] focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-[var(--kb-accent-primary-fg)]"
      >
        Skip to main content
      </a>

      <header className="sticky top-0 z-40 border-b border-[var(--kb-border)] bg-[var(--kb-bg-secondary)]/95 backdrop-blur-sm">
        <PageContainer>
          <div className="flex h-[var(--kb-header-height)] items-center justify-between gap-4">
            <div className="flex items-center gap-6 min-w-0">
              <BrandMark onNavigate={handleNavigate} />

              <nav aria-label="Primary navigation" className="hidden md:flex items-center gap-1">
                {NAV_ITEMS.map((item) => (
                  <NavItem
                    key={item.target.name}
                    target={item.target}
                    active={isNavActive(route, item.target)}
                    onNavigate={handleNavigate}
                    icon={item.icon}
                    layout="desktop"
                  >
                    {item.label}
                  </NavItem>
                ))}
              </nav>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {statusSlot && <div className="hidden sm:flex items-center">{statusSlot}</div>}
              {authSlot && <div className="hidden sm:flex items-center">{authSlot}</div>}
              <div className="md:hidden">
                <IconButton
                  label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
                  aria-expanded={mobileMenuOpen}
                  aria-controls="mobile-navigation-panel"
                  onClick={() => setMobileMenuOpen((open) => !open)}
                >
                  {mobileMenuOpen ? <CloseIcon /> : <MenuIcon />}
                </IconButton>
              </div>
            </div>
          </div>
        </PageContainer>

        {mobileMenuOpen && (
          <nav
            id="mobile-navigation-panel"
            aria-label="Mobile navigation"
            className="border-t border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] md:hidden"
          >
            <PageContainer className="py-3 flex flex-col gap-1">
              {NAV_ITEMS.map((item) => (
                <NavItem
                  key={item.target.name}
                  target={item.target}
                  active={isNavActive(route, item.target)}
                  onNavigate={handleNavigate}
                  icon={item.icon}
                  layout="mobile"
                >
                  {item.label}
                </NavItem>
              ))}
              {(statusSlot || authSlot) && (
                <div className="mt-2 flex flex-wrap items-center gap-3 border-t border-[var(--kb-border)] pt-3 px-4 sm:hidden">
                  {statusSlot}
                  {authSlot}
                </div>
              )}
            </PageContainer>
          </nav>
        )}
      </header>

      {!isOnline && (
        <div
          role="status"
          aria-live="polite"
          className="border-b border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] text-[var(--kb-warning)]"
        >
          <PageContainer className="flex items-center gap-2 py-2 text-[var(--kb-text-xs)] font-medium">
            <AlertIcon className="h-4 w-4 shrink-0" />
            <span>You are offline. Live updates are paused until your connection returns.</span>
          </PageContainer>
        </div>
      )}

      <main id="main-content" className="flex-1 py-8 sm:py-10">
        {children}
      </main>

      <footer className="border-t border-[var(--kb-border)] bg-[var(--kb-bg-secondary)]">
        <PageContainer className="py-6 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            Krikbuzz Live — Real-time cricket match centre with grounded AI.
          </p>
          <p className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            India AI Open 2026 · Accessible &amp; Resilient UI (Module 18)
          </p>
        </PageContainer>
      </footer>
    </div>
  );
}
