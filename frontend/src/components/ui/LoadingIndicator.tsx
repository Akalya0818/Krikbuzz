import { cn } from "../../lib/cn";

export interface LoadingIndicatorProps {
  label?: string;
  className?: string;
  size?: "sm" | "md";
}

export function LoadingIndicator({
  label = "Loading",
  className,
  size = "md",
}: LoadingIndicatorProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn("inline-flex items-center gap-2.5 text-[var(--kb-text-secondary)]", className)}
    >
      <span
        aria-hidden="true"
        className={cn(
          "rounded-full border-2 border-[var(--kb-border-strong)] border-t-[var(--kb-accent-primary)] animate-spin",
          size === "sm" ? "h-4 w-4" : "h-5 w-5",
        )}
      />
      <span className="text-[var(--kb-text-sm)]">{label}</span>
    </div>
  );
}
