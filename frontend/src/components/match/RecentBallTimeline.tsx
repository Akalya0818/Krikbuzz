import { cn } from "../../lib/cn";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import type { BallEvent } from "../../types/match";

export interface RecentBallTimelineProps {
  deliveries: BallEvent[];
  title?: string;
}

function formatBallChip(ball: BallEvent): { label: string; style: string; accessible: string } {
  const overLabel =
    ball.isLegal && ball.ballInOver !== null
      ? `Over ${ball.over - 1}.${ball.ballInOver}`
      : `Over ${ball.over} extra`;

  if (ball.isWicket) {
    return {
      label: "W",
      style: "bg-[var(--kb-error-bg)] text-[var(--kb-error)] border-[var(--kb-error-border)]",
      accessible: `${overLabel}: Wicket, ${ball.batter} dismissed`,
    };
  }
  if (ball.extraType === "wide") {
    return {
      label: ball.totalRuns > 1 ? `${ball.totalRuns}wd` : "wd",
      style: "bg-[var(--kb-warning-bg)] text-[var(--kb-warning)] border-[var(--kb-warning-border)]",
      accessible: `${overLabel}: Wide, ${ball.totalRuns} total runs`,
    };
  }
  if (ball.extraType === "no_ball") {
    return {
      label: ball.runsBatter > 0 ? `nb+${ball.runsBatter}` : "nb",
      style: "bg-[var(--kb-warning-bg)] text-[var(--kb-warning)] border-[var(--kb-warning-border)]",
      accessible: `${overLabel}: No ball, ${ball.totalRuns} total runs`,
    };
  }
  if (ball.extraType === "bye") {
    return {
      label: `${ball.totalRuns}b`,
      style: "bg-[var(--kb-surface-elevated)] text-[var(--kb-text-secondary)] border-[var(--kb-border-strong)]",
      accessible: `${overLabel}: ${ball.totalRuns} bye${ball.totalRuns === 1 ? "" : "s"}`,
    };
  }
  if (ball.extraType === "leg_bye") {
    return {
      label: `${ball.totalRuns}lb`,
      style: "bg-[var(--kb-surface-elevated)] text-[var(--kb-text-secondary)] border-[var(--kb-border-strong)]",
      accessible: `${overLabel}: ${ball.totalRuns} leg bye${ball.totalRuns === 1 ? "" : "s"}`,
    };
  }
  if (ball.runsBatter === 6) {
    return {
      label: "6",
      style:
        "bg-[var(--kb-accent-primary)] text-[var(--kb-accent-primary-fg)] border-[var(--kb-accent-primary)] font-bold",
      accessible: `${overLabel}: Six by ${ball.batter}`,
    };
  }
  if (ball.runsBatter === 4) {
    return {
      label: "4",
      style:
        "bg-[var(--kb-accent-secondary-muted)] text-[var(--kb-accent-secondary)] border-[var(--kb-accent-secondary)]/50 font-bold",
      accessible: `${overLabel}: Four by ${ball.batter}`,
    };
  }
  return {
    label: ball.runsBatter === 0 ? "•" : String(ball.runsBatter),
    style:
      ball.runsBatter === 0
        ? "bg-[var(--kb-bg-secondary)] text-[var(--kb-text-muted)] border-[var(--kb-border)]"
        : "bg-[var(--kb-surface-elevated)] text-[var(--kb-text-primary)] border-[var(--kb-border-strong)]",
    accessible:
      ball.runsBatter === 0
        ? `${overLabel}: Dot ball`
        : `${overLabel}: ${ball.runsBatter} run${ball.runsBatter === 1 ? "" : "s"} by ${ball.batter}`,
  };
}

export function RecentBallTimeline({
  deliveries,
  title = "Recent Balls",
}: RecentBallTimelineProps) {
  const latest = deliveries.length > 0 ? deliveries[deliveries.length - 1] : null;

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
          {title}
        </h3>
        {latest && (
          <span className="kb-tabular font-[var(--kb-font-mono)] text-[0.6875rem] text-[var(--kb-text-muted)]">
            Over {latest.over}
          </span>
        )}
      </div>

      {deliveries.length === 0 ? (
        <p className="text-[var(--kb-text-sm)] text-[var(--kb-text-muted)]">
          No deliveries recorded for this over yet.
        </p>
      ) : (
        <div
          role="list"
          aria-label="Recent deliveries timeline"
          className="flex items-center gap-2 overflow-x-auto pb-1"
        >
          {deliveries.map((ball, idx) => {
            const prev = idx > 0 ? deliveries[idx - 1] : null;
            const showOverBreak = prev !== null && prev.over !== ball.over;
            const chip = formatBallChip(ball);
            return (
              <div key={ball.seq} className="flex items-center gap-2 shrink-0">
                {showOverBreak && (
                  <span
                    aria-hidden="true"
                    className="h-6 w-px bg-[var(--kb-border-strong)]"
                    title={`Over ${ball.over}`}
                  />
                )}
                <span
                  role="listitem"
                  aria-label={chip.accessible}
                  title={ball.commentary?.text ?? chip.accessible}
                  className={cn(
                    "kb-tabular inline-flex h-10 min-w-10 items-center justify-center rounded-[var(--kb-radius-pill)] border px-2 font-[var(--kb-font-mono)] text-[var(--kb-text-xs)] font-semibold",
                    chip.style,
                  )}
                >
                  {chip.label}
                </span>
              </div>
            );
          })}
        </div>
      )}

      {latest?.commentary && (
        <div className="flex flex-wrap items-center gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-2 text-[var(--kb-text-sm)] text-[var(--kb-text-secondary)]">
          <Badge variant={latest.commentary.source === "ai" ? "upcoming" : "completed"}>
            {latest.commentary.source === "ai" ? "AI" : "Template"}
          </Badge>
          <span className="min-w-0 flex-1">{latest.commentary.text}</span>
        </div>
      )}
    </Card>
  );
}
