import type { HTMLAttributes } from "react";
import { cn } from "../../lib/cn";

export type CardVariant = "standard" | "elevated" | "interactive";

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  variant?: CardVariant;
}

const variantClasses: Record<CardVariant, string> = {
  standard: "bg-[var(--kb-surface)] border border-[var(--kb-border)] shadow-[var(--kb-shadow-sm)]",
  elevated:
    "bg-[var(--kb-surface-elevated)] border border-[var(--kb-border-strong)] shadow-[var(--kb-shadow-md)]",
  interactive:
    "bg-[var(--kb-surface)] border border-[var(--kb-border)] hover:bg-[var(--kb-surface-elevated)] hover:border-[var(--kb-border-strong)] transition-colors duration-[var(--kb-transition-fast)]",
};

export function Card({ variant = "standard", className, children, ...rest }: CardProps) {
  return (
    <div
      className={cn("rounded-[var(--kb-radius-md)] p-5", variantClasses[variant], className)}
      {...rest}
    >
      {children}
    </div>
  );
}
