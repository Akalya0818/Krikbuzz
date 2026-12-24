import { Card } from "../ui/Card";
import type { BowlerScorecardRow } from "../../types/match";

export interface BowlingScorecardTableProps {
  rows: BowlerScorecardRow[];
}

export function BowlingScorecardTable({ rows }: BowlingScorecardTableProps) {
  return (
    <Card className="p-0 overflow-hidden">
      <div className="border-b border-[var(--kb-border)] px-5 py-3.5">
        <h3 className="text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
          Bowling Scorecard
        </h3>
      </div>

      {rows.length === 0 ? (
        <p className="px-5 py-6 text-[var(--kb-text-sm)] text-[var(--kb-text-muted)]">
          No bowling figures recorded yet.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[26rem] border-collapse text-left text-[var(--kb-text-sm)]">
            <thead>
              <tr className="border-b border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] text-[0.6875rem] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
                <th scope="col" className="px-5 py-2.5">Bowler</th>
                <th scope="col" className="px-3 py-2.5 text-right">O</th>
                <th scope="col" className="px-3 py-2.5 text-right">R</th>
                <th scope="col" className="px-3 py-2.5 text-right">W</th>
                <th scope="col" className="px-5 py-2.5 text-right">Econ</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--kb-border)]">
              {rows.map((bw) => (
                <tr key={bw.playerId} className="hover:bg-[var(--kb-surface-elevated)]/50">
                  <td className="px-5 py-2.5 font-medium text-[var(--kb-text-primary)] whitespace-nowrap">
                    {bw.name}
                  </td>
                  <td className="kb-tabular px-3 py-2.5 text-right font-[var(--kb-font-mono)] text-[var(--kb-text-secondary)]">
                    {bw.overs}
                  </td>
                  <td className="kb-tabular px-3 py-2.5 text-right font-[var(--kb-font-mono)] text-[var(--kb-text-secondary)]">
                    {bw.runsConceded}
                  </td>
                  <td className="kb-tabular px-3 py-2.5 text-right font-[var(--kb-font-mono)] font-semibold text-[var(--kb-accent-secondary)]">
                    {bw.wickets}
                  </td>
                  <td className="kb-tabular px-5 py-2.5 text-right font-[var(--kb-font-mono)] text-[var(--kb-text-muted)]">
                    {bw.legalBalls > 0 ? ((bw.runsConceded * 6) / bw.legalBalls).toFixed(2) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
