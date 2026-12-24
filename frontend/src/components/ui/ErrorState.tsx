import { Button } from "./Button";
import { Card } from "./Card";
import { AlertIcon, RefreshIcon } from "./Icons";

export interface ErrorStateProps {
  title?: string;
  description: string;
  onRetry?: () => void;
  retryLabel?: string;
}

export function ErrorState({
  title = "Unable to load",
  description,
  onRetry,
  retryLabel = "Try again",
}: ErrorStateProps) {
  return (
    <Card
      role="alert"
      className="flex flex-col items-center justify-center text-center py-10 px-6 border-[var(--kb-error-border)] bg-[var(--kb-error-bg)]"
    >
      <div
        aria-hidden="true"
        className="mb-3 flex h-11 w-11 items-center justify-center rounded-[var(--kb-radius-pill)] border border-[var(--kb-error-border)] bg-[var(--kb-surface)] text-[var(--kb-error)]"
      >
        <AlertIcon />
      </div>
      <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)]">
        {title}
      </h3>
      <p className="mt-2 max-w-md text-[var(--kb-text-sm)] text-[var(--kb-text-secondary)]">
        {description}
      </p>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry} className="mt-5">
          <RefreshIcon className="h-4 w-4" />
          {retryLabel}
        </Button>
      )}
    </Card>
  );
}
