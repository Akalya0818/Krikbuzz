import type { ReactNode } from "react";
import { cn } from "../../lib/cn";
import { routeToPath, type AppRoute } from "../../lib/router";

export interface NavItemProps {
  target: AppRoute;
  active: boolean;
  onNavigate: (route: AppRoute) => void;
  icon?: ReactNode;
  children: ReactNode;
  layout?: "desktop" | "mobile";
}

export function NavItem({
  target,
  active,
  onNavigate,
  icon,
  children,
  layout = "desktop",
}: NavItemProps) {
  return (
    <a
      href={routeToPath(target)}
      aria-current={active ? "page" : undefined}
      onClick={(e) => {
        if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
          e.preventDefault();
          onNavigate(target);
        }
      }}
      className={cn(
        "relative inline-flex items-center gap-2 font-medium transition-colors duration-[var(--kb-transition-fast)] whitespace-nowrap",
        layout === "desktop"
          ? "min-h-10 rounded-[var(--kb-radius-sm)] px-3.5 text-[var(--kb-text-sm)]"
          : "min-h-12 w-full rounded-[var(--kb-radius-sm)] px-4 text-[var(--kb-text-body)]",
        active
          ? "bg-[var(--kb-accent-primary-muted)] text-[var(--kb-accent-primary)]"
          : "text-[var(--kb-text-secondary)] hover:bg-[var(--kb-surface)] hover:text-[var(--kb-text-primary)]",
      )}
    >
      {icon}
      <span>{children}</span>
      {active && layout === "desktop" && (
        <span
          aria-hidden="true"
          className="absolute inset-x-3 -bottom-[13px] h-0.5 rounded-full bg-[var(--kb-accent-primary)]"
        />
      )}
    </a>
  );
}
