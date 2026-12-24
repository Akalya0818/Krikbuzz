import { Card } from "../ui/Card";
import type { BatterScorecardRow } from "../../types/match";

export interface BattingScorecardTableProps {
  rows: BatterScorecardRow[];
  strikerId: string | null;
  inningsStatus: string;
}

function formatDismissal(row: BatterScorecardRow, inningsStatus: string): string {
  if (row.isOut) {
    return row.dismissalType ? row.dismissalType.replace(/_/g, " ") : "out";
  }
  if (row.balls === 0 && row.runs === 0) {
    return inningsStatus === "completed" ? "did not bat" : "yet to bat";
  }
  return "not out";
}

export function BattingScorecardTable({
  rows,
  strikerId,
  inningsStatus,
}: BattingScorecardTableProps) {
  return (
    <Card className="p-0 overflow-hidden">
      <div className="border-b border-[var(--kb-border)] px-5 py-3.5">
        <h3 className="text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
          Batting Scorecard
        </h3>
      </div>

      {rows.length === 0 ? (
        <p className="px-5 py-6 text-[var(--kb-text-sm)] text-[var(--kb-text-muted)]">
          No batting entries available yet.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[34rem] border-collapse text-left text-[var(--kb-text-sm)]">
            <thead>
              <tr className="border-b border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] text-[0.6875rem] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
                <th scope="col" className="px-5 py-2.5">Batter</th>
                <th scope="col" className="px-3 py-2.5">Status</th>
                <th scope="col" className="px-3 py-2.5 text-right">R</th>
                <th scope="col" className="px-3 py-2.5 text-right">B</th>
                <th scope="col" className="px-3 py-2.5 text-right">4s</th>
                <th scope="col" className="px-3 py-2.5 text-right">6s</th>
                <th scope="col" className="px-5 py-2.5 text-right">SR</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--kb-border)]">
              {rows.map((b) => {
                const isStriker = inningsStatus === "in_progress" && b.playerId === strikerId;
                return (
                  <tr key={b.playerId} className="hover:bg-[var(--kb-surface-elevated)]/50">
                    <td className="px-5 py-2.5 font-medium text-[var(--kb-text-primary)] whitespace-nowrap">
                      {b.name}
                      {isStriker && (
                        <span className="ml-1 text-[var(--kb-accent-primary)]" aria-label="on strike">
                          *
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-[var(--kb-text-xs)] capitalize text-[var(--kb-text-muted)] whitespace-nowrap">
                      {formatDismissal(b, inningsStatus)}
                    </td>
                    <td className="kb-tabular px-3 py-2.5 text-right font-[var(--kb-font-mono)] font-semibold text-[var(--kb-text-primary)]">
                      {b.runs}
                    </td>
                    <td className="kb-tabular px-3 py-2.5 text-right font-[var(--kb-font-mono)] text-[var(--kb-text-secondary)]">
                      {b.balls}
                    </td>
                    <td className="kb-tabular px-3 py-2.5 text-right font-[var(--kb-font-mono)] text-[var(--kb-text-secondary)]">
                      {b.fours}
                    </td>
                    <td className="kb-tabular px-3 py-2.5 text-right font-[var(--kb-font-mono)] text-[var(--kb-text-secondary)]">
                      {b.sixes}
                    </td>
                    <td className="kb-tabular px-5 py-2.5 text-right font-[var(--kb-font-mono)] text-[var(--kb-text-muted)]">
                      {b.balls > 0 ? b.strikeRate.toFixed(1) : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
