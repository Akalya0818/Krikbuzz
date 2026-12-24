import { cn } from "../../lib/cn";

export interface ScoreTypographyProps {
  runs: string | number;
  wickets: string | number;
  className?: string;
  size?: "md" | "lg";
}

export function ScoreTypography({
  runs,
  wickets,
  className,
  size = "lg",
}: ScoreTypographyProps) {
  return (
    <span
      className={cn(
        "kb-tabular inline-flex items-baseline font-[var(--kb-font-mono)] font-bold tracking-tight text-[var(--kb-text-primary)]",
        size === "lg" ? "text-[var(--kb-text-score)] leading-none" : "text-2xl leading-none",
        className,
      )}
    >
      <span>{runs}</span>
      <span className="mx-0.5 text-[var(--kb-text-muted)] font-semibold">/</span>
      <span>{wickets}</span>
    </span>
  );
}
