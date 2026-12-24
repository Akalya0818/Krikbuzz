import type { ReactNode } from "react";
import { Card } from "./Card";

export interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}

export function EmptyState({ icon, title, description, action }: EmptyStateProps) {
  return (
    <Card className="flex flex-col items-center justify-center text-center py-12 px-6">
      {icon && (
        <div
          aria-hidden="true"
          className="mb-4 flex h-12 w-12 items-center justify-center rounded-[var(--kb-radius-pill)] border border-[var(--kb-border-strong)] bg-[var(--kb-surface-elevated)] text-[var(--kb-accent-secondary)]"
        >
          {icon}
        </div>
      )}
      <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)]">
        {title}
      </h3>
      <p className="mt-2 max-w-md text-[var(--kb-text-sm)] leading-relaxed text-[var(--kb-text-muted)]">
        {description}
      </p>
      {action && <div className="mt-6">{action}</div>}
    </Card>
  );
}
