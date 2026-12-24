import { cn } from "../../lib/cn";

export interface TeamAvatarProps {
  code: string;
  tone?: "emerald" | "blue" | "slate";
  size?: "sm" | "md" | "lg";
  className?: string;
}

const toneClasses = {
  emerald:
    "bg-[var(--kb-accent-primary-muted)] text-[var(--kb-accent-primary)] border-[var(--kb-success-border)]",
  blue: "bg-[var(--kb-accent-secondary-muted)] text-[var(--kb-accent-secondary)] border-[var(--kb-border-strong)]",
  slate:
    "bg-[var(--kb-surface-elevated)] text-[var(--kb-text-primary)] border-[var(--kb-border-strong)]",
};

const sizeClasses = {
  sm: "h-8 w-8 text-[0.6875rem]",
  md: "h-10 w-10 text-[var(--kb-text-xs)]",
  lg: "h-12 w-12 text-[var(--kb-text-sm)]",
};

export function TeamAvatar({ code, tone = "slate", size = "md", className }: TeamAvatarProps) {
  const label = code.trim().slice(0, 3).toUpperCase() || "TM";
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-[var(--kb-radius-pill)] border",
        "font-[var(--kb-font-mono)] font-bold tracking-wider select-none",
        toneClasses[tone],
        sizeClasses[size],
        className,
      )}
    >
      {label}
    </span>
  );
}
