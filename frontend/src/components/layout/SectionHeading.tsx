import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

export interface SectionHeadingProps {
  title: string;
  eyebrow?: string;
  description?: string;
  as?: "h2" | "h3";
  action?: ReactNode;
  className?: string;
}

export function SectionHeading({
  title,
  eyebrow,
  description,
  as = "h2",
  action,
  className,
}: SectionHeadingProps) {
  const Tag = as;
  return (
    <div
      className={cn(
        "flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between",
        className,
      )}
    >
      <div className="min-w-0">
        {eyebrow && (
          <p className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-[0.12em] text-[var(--kb-accent-primary)]">
            {eyebrow}
          </p>
        )}
        <Tag className="mt-1 text-[var(--kb-text-h2)] font-bold text-[var(--kb-text-primary)]">
          {title}
        </Tag>
        {description && (
          <p className="mt-1 text-[var(--kb-text-sm)] text-[var(--kb-text-muted)]">
            {description}
          </p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
