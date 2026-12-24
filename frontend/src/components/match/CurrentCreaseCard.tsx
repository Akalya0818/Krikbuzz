import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import type { InningsDetail } from "../../types/match";

export interface CurrentCreaseCardProps {
  innings: InningsDetail;
}

export function CurrentCreaseCard({ innings }: CurrentCreaseCardProps) {
  const striker = innings.battingScorecard.find((b) => b.playerId === innings.strikerId) ?? null;
  const nonStriker =
    innings.battingScorecard.find((b) => b.playerId === innings.nonStrikerId) ?? null;
  const bowler = innings.bowlingScorecard.find((b) => b.playerId === innings.currentBowlerId) ?? null;

  const activeBatters = [
    striker ? { ...striker, onStrike: true } : null,
    nonStriker ? { ...nonStriker, onStrike: false } : null,
  ].filter((x): x is NonNullable<typeof x> => x !== null);

  if (innings.status !== "in_progress" || (activeBatters.length === 0 && !bowler)) {
    return null;
  }

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <Card className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h3 className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
            At the Crease
          </h3>
          <span className="text-[0.6875rem] text-[var(--kb-text-muted)]">R (B) · 4s/6s · SR</span>
        </div>
        {activeBatters.length === 0 ? (
          <p className="text-[var(--kb-text-sm)] text-[var(--kb-text-muted)]">
            No active batter information available.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {activeBatters.map((b) => (
              <li
                key={b.playerId}
                className="flex items-center justify-between gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-2.5"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className="truncate text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
                    {b.name}
                    {b.onStrike && (
                      <span
                        aria-label="on strike"
                        className="ml-1 text-[var(--kb-accent-primary)]"
                      >
                        *
                      </span>
                    )}
                  </span>
                  {b.onStrike && (
                    <Badge variant="success" className="text-[0.625rem] px-1.5 py-0">
                      Strike
                    </Badge>
                  )}
                </div>
                <div className="kb-tabular flex items-baseline gap-2.5 font-[var(--kb-font-mono)] text-[var(--kb-text-xs)] shrink-0">
                  <span className="text-[var(--kb-text-sm)] font-bold text-[var(--kb-text-primary)]">
                    {b.runs}
                    <span className="text-[var(--kb-text-muted)] font-normal">({b.balls})</span>
                  </span>
                  <span className="hidden sm:inline text-[var(--kb-text-muted)]">
                    {b.fours}/{b.sixes}
                  </span>
                  <span className="text-[var(--kb-text-secondary)]">{b.strikeRate.toFixed(1)}</span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h3 className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
            Current Bowler
          </h3>
          <span className="text-[0.6875rem] text-[var(--kb-text-muted)]">O · R · W · Econ</span>
        </div>
        {bowler ? (
          <div className="flex items-center justify-between gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-3">
            <span className="truncate text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
              {bowler.name}
            </span>
            <div className="kb-tabular flex items-baseline gap-3 font-[var(--kb-font-mono)] text-[var(--kb-text-xs)] shrink-0">
              <span className="text-[var(--kb-text-secondary)]">{bowler.overs}</span>
              <span className="text-[var(--kb-text-secondary)]">{bowler.runsConceded}</span>
              <span className="text-[var(--kb-text-sm)] font-bold text-[var(--kb-accent-secondary)]">
                {bowler.wickets}w
              </span>
              <span className="text-[var(--kb-text-muted)]">
                {bowler.legalBalls > 0
                  ? ((bowler.runsConceded * 6) / bowler.legalBalls).toFixed(2)
                  : "—"}
              </span>
            </div>
          </div>
        ) : (
          <p className="text-[var(--kb-text-sm)] text-[var(--kb-text-muted)]">
            Waiting for bowler assignment.
          </p>
        )}
      </Card>
    </div>
  );
}
