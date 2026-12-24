import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "../../lib/cn";

export type ButtonVariant = "primary" | "secondary" | "outline" | "ghost";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
}

const variantClasses: Record<ButtonVariant, string> = {
  primary:
    "bg-[var(--kb-accent-primary)] text-[var(--kb-accent-primary-fg)] hover:bg-[var(--kb-accent-primary-hover)] font-semibold",
  secondary:
    "bg-[var(--kb-surface-elevated)] text-[var(--kb-text-primary)] border border-[var(--kb-border)] hover:bg-[var(--kb-surface-interactive)] hover:border-[var(--kb-border-strong)]",
  outline:
    "bg-transparent text-[var(--kb-text-primary)] border border-[var(--kb-border-strong)] hover:bg-[var(--kb-surface)]",
  ghost:
    "bg-transparent text-[var(--kb-text-secondary)] hover:text-[var(--kb-text-primary)] hover:bg-[var(--kb-surface)]",
};

const sizeClasses: Record<ButtonSize, string> = {
  sm: "min-h-9 px-3 text-[var(--kb-text-xs)] gap-1.5",
  md: "min-h-11 px-4 text-[var(--kb-text-sm)] gap-2",
  lg: "min-h-12 px-5 text-[var(--kb-text-body)] gap-2",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    variant = "primary",
    size = "md",
    loading = false,
    disabled,
    className,
    children,
    type = "button",
    ...rest
  },
  ref,
) {
  const isDisabled = Boolean(disabled || loading);
  return (
    <button
      ref={ref}
      type={type}
      disabled={isDisabled}
      aria-busy={loading || undefined}
      className={cn(
        "inline-flex items-center justify-center rounded-[var(--kb-radius-sm)] font-medium",
        "transition-colors duration-[var(--kb-transition-fast)] cursor-pointer select-none",
        "disabled:opacity-50 disabled:cursor-not-allowed",
        variantClasses[variant],
        sizeClasses[size],
        className,
      )}
      {...rest}
    >
      {loading && (
        <span
          aria-hidden="true"
          className="h-4 w-4 rounded-full border-2 border-current border-t-transparent animate-spin"
        />
      )}
      {children}
    </button>
  );
});
