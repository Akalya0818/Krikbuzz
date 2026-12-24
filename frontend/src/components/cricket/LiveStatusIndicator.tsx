import { cn } from "../../lib/cn";

export interface LiveStatusIndicatorProps {
  label?: string;
  className?: string;
}

export function LiveStatusIndicator({ label = "Live", className }: LiveStatusIndicatorProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-error)]",
        className,
      )}
    >
      <span className="relative flex h-2 w-2" aria-hidden="true">
        <span className="absolute inline-flex h-full w-full rounded-full bg-[var(--kb-error)] opacity-75 animate-ping" />
        <span className="relative inline-flex h-2 w-2 rounded-full bg-[var(--kb-error)]" />
      </span>
      <span>{label}</span>
    </span>
  );
}
