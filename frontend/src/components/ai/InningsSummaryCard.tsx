import type { InningsSummaryResponse } from "../../types/ai";
import { Badge } from "../ui/Badge";
import { SummaryHighlight } from "./SummaryHighlight";

export interface InningsSummaryCardProps {
  summary: InningsSummaryResponse;
}

export function InningsSummaryCard({ summary }: InningsSummaryCardProps) {
  const isAi = summary.source === "ai";
  const ov = summary.overview;
  const topBatters = summary.battingAnalysis.topPerformers ?? [];
  const topBowlers = summary.bowlingAnalysis.bestPerformers ?? [];
  const phases = summary.progression.phases ? Object.entries(summary.progression.phases) : [];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h4 className="text-[var(--kb-text-body)] font-semibold text-[var(--kb-text-primary)]">
            {ov.battingTeam ?? "Innings"} · Cycle {summary.cycle} · Inn {summary.inningsNo}
          </h4>
          {typeof ov.totalRuns === "number" && typeof ov.wickets === "number" && (
            <span className="kb-tabular text-[var(--kb-text-sm)] font-bold text-[var(--kb-accent-primary)]">
              {ov.totalRuns}/{ov.wickets}
              {ov.overs ? ` (${ov.overs} ov)` : ""}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant={isAi ? "upcoming" : "warning"}>
            {isAi ? "AI Summary" : "Template Fallback"}
          </Badge>
          {isAi && summary.model && (
            <span className="text-[11px] text-[var(--kb-text-muted)]">{summary.model}</span>
          )}
          {summary.cached && <Badge variant="completed">Cached</Badge>}
        </div>
      </div>

      {!isAi && (
        <p className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-warning)]">
          Generated from verified backend match statistics (deterministic template fallback) — not
          an LLM-written narrative.
        </p>
      )}

      <div className="flex flex-col gap-2">
        <span className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
          Key Highlights
        </span>
        <ol className="flex flex-col gap-2">
          {summary.highlights.map((text, idx) => (
            <SummaryHighlight key={`${summary.inningsId}-h-${idx}`} index={idx} text={text} />
          ))}
        </ol>
      </div>

      {summary.assessment && (
        <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-primary)]/40 px-3.5 py-2.5">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
            Assessment
          </span>
          <p className="mt-1 text-[var(--kb-text-sm)] leading-relaxed text-[var(--kb-text-secondary)]">
            {summary.assessment}
          </p>
        </div>
      )}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {typeof ov.runRate === "number" && (
          <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-2">
            <span className="block text-[11px] text-[var(--kb-text-muted)]">Run Rate</span>
            <span className="kb-tabular text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
              {ov.runRate}
            </span>
          </div>
        )}
        {typeof ov.extras === "number" && (
          <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-2">
            <span className="block text-[11px] text-[var(--kb-text-muted)]">Extras</span>
            <span className="kb-tabular text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
              {ov.extras}
            </span>
          </div>
        )}
        {typeof ov.fours === "number" && (
          <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-2">
            <span className="block text-[11px] text-[var(--kb-text-muted)]">Fours</span>
            <span className="kb-tabular text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
              {ov.fours}
            </span>
          </div>
        )}
        {typeof ov.sixes === "number" && (
          <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-2">
            <span className="block text-[11px] text-[var(--kb-text-muted)]">Sixes</span>
            <span className="kb-tabular text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
              {ov.sixes}
            </span>
          </div>
        )}
      </div>

      {(topBatters.length > 0 || topBowlers.length > 0) && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {topBatters.length > 0 && (
            <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] p-3">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
                Top Batters
              </span>
              <ul className="mt-2 flex flex-col gap-1.5 text-[var(--kb-text-xs)]">
                {topBatters.map((b) => (
                  <li key={b.name} className="flex items-center justify-between gap-2">
                    <span className="truncate text-[var(--kb-text-primary)]">{b.name}</span>
                    <span className="kb-tabular text-[var(--kb-text-secondary)] shrink-0">
                      {b.runs} ({b.balls})
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {topBowlers.length > 0 && (
            <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] p-3">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
                Best Bowlers
              </span>
              <ul className="mt-2 flex flex-col gap-1.5 text-[var(--kb-text-xs)]">
                {topBowlers.map((bw) => (
                  <li key={bw.name} className="flex items-center justify-between gap-2">
                    <span className="truncate text-[var(--kb-text-primary)]">{bw.name}</span>
                    <span className="kb-tabular text-[var(--kb-text-secondary)] shrink-0">
                      {bw.wickets}/{bw.runsConceded} ({bw.overs})
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {phases.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {phases.map(([name, phase]) => (
            <span
              key={name}
              className="rounded-[var(--kb-radius-pill)] border border-[var(--kb-border)] bg-[var(--kb-surface-elevated)] px-3 py-1 kb-tabular text-[11px] text-[var(--kb-text-secondary)]"
            >
              <span className="capitalize font-semibold text-[var(--kb-text-primary)]">{name}</span>{" "}
              ({phase.oversRange}): {phase.runs}/{phase.wickets} · RR {phase.runRate}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
