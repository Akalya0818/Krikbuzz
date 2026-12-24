import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "../../lib/cn";

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  size?: "sm" | "md";
}

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { label, size = "md", className, children, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      title={label}
      className={cn(
        "inline-flex items-center justify-center rounded-[var(--kb-radius-sm)]",
        "border border-[var(--kb-border)] bg-[var(--kb-surface)] text-[var(--kb-text-secondary)]",
        "hover:bg-[var(--kb-surface-elevated)] hover:text-[var(--kb-text-primary)] hover:border-[var(--kb-border-strong)]",
        "transition-colors duration-[var(--kb-transition-fast)] cursor-pointer",
        "disabled:opacity-50 disabled:cursor-not-allowed",
        size === "sm" ? "h-9 w-9" : "h-11 w-11",
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
});
