import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "../../lib/cn";

export type BadgeVariant = "live" | "upcoming" | "completed" | "success" | "warning" | "error";

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  variant: BadgeVariant;
  icon?: ReactNode;
}

const variantClasses: Record<BadgeVariant, string> = {
  live: "bg-[var(--kb-error-bg)] text-[var(--kb-error)] border-[var(--kb-error-border)]",
  upcoming:
    "bg-[var(--kb-accent-secondary-muted)] text-[var(--kb-accent-secondary)] border-[var(--kb-border-strong)]",
  completed:
    "bg-[var(--kb-surface-elevated)] text-[var(--kb-text-secondary)] border-[var(--kb-border-strong)]",
  success: "bg-[var(--kb-success-bg)] text-[var(--kb-success)] border-[var(--kb-success-border)]",
  warning: "bg-[var(--kb-warning-bg)] text-[var(--kb-warning)] border-[var(--kb-warning-border)]",
  error: "bg-[var(--kb-error-bg)] text-[var(--kb-error)] border-[var(--kb-error-border)]",
};

export function Badge({ variant, icon, className, children, ...rest }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-[var(--kb-radius-pill)] border px-2.5 py-0.5",
        "text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider whitespace-nowrap",
        variantClasses[variant],
        className,
      )}
      {...rest}
    >
      {icon}
      <span>{children}</span>
    </span>
  );
}
