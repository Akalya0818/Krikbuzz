import { routeToPath, type AppRoute } from "../../lib/router";

export interface BrandMarkProps {
  onNavigate: (route: AppRoute) => void;
}

export function BrandMark({ onNavigate }: BrandMarkProps) {
  const home: AppRoute = { name: "home" };
  return (
    <a
      href={routeToPath(home)}
      onClick={(e) => {
        if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
          e.preventDefault();
          onNavigate(home);
        }
      }}
      aria-label="Krikbuzz Live home"
      className="inline-flex items-center gap-2.5 rounded-[var(--kb-radius-sm)] py-1 pr-2 shrink-0"
    >
      <svg
        width="32"
        height="32"
        viewBox="0 0 32 32"
        fill="none"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect
          x="1"
          y="1"
          width="30"
          height="30"
          rx="8"
          fill="#102a22"
          stroke="#22c55e"
          strokeWidth="1.5"
        />
        <path
          d="M11 23V9m5 14V7m5 16V9"
          stroke="#22c55e"
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <path d="M9.5 11.5h13" stroke="#38bdf8" strokeWidth="1.8" strokeLinecap="round" />
      </svg>
      <span className="flex items-baseline gap-1 font-[var(--kb-font-display)] text-lg font-bold tracking-tight">
        <span className="text-[var(--kb-text-primary)]">Krikbuzz</span>
        <span className="text-[var(--kb-accent-primary)]">Live</span>
      </span>
    </a>
  );
}
