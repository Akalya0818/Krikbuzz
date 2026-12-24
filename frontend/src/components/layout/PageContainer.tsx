import type { HTMLAttributes } from "react";
import { cn } from "../../lib/cn";

export interface PageContainerProps extends HTMLAttributes<HTMLDivElement> {
  size?: "default" | "narrow";
}

export function PageContainer({
  size = "default",
  className,
  children,
  ...rest
}: PageContainerProps) {
  return (
    <div
      className={cn(
        "mx-auto w-full px-4 sm:px-6 lg:px-8",
        size === "narrow" ? "max-w-4xl" : "max-w-[var(--kb-container-max)]",
        className,
      )}
      {...rest}
    >
      {children}
    </div>
  );
}
