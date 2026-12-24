export interface CommentaryPayload {
  source: "template" | "ai";
  text: string;
}

export interface ScoreboardSnapshot {
  runs: number;
  wickets: number;
  legalDeliveries: number;
  overs: string;
  runRate: number;
  target: number | null;
}

export interface BallEvent {
  type: "ball";
  v: number;
  seq: number;
  matchId: string;
  cycle: number;
  innings: number;
  over: number;
  ballInOver: number | null;
  deliveryIndex: number;
  isLegal: boolean;
  extraType: string | null;
  runsBatter: number;
  runsExtras: number;
  totalRuns: number;
  isWicket: boolean;
  dismissalType: string | null;
  batterId: string;
  batter: string;
  nonStrikerId: string;
  nonStriker: string;
  bowlerId: string;
  bowler: string;
  battingTeam: string;
  bowlingTeam: string;
  scoreboard: ScoreboardSnapshot;
  commentary: CommentaryPayload | null;
  transition: string | null;
  cycleResult: string | null;
  createdAt: string;
}

export interface BallsReplayResponse {
  balls: BallEvent[];
}

export interface TeamSummary {
  id: string;
  name: string;
  shortCode: string;
}

export interface MatchListItem {
  id: string;
  title: string;
  status: string;
  oversPerInnings: number;
  teamA: TeamSummary;
  teamB: TeamSummary;
  cycle: number | null;
  innings: number | null;
  lastSeq: number;
  battingTeam: string | null;
  bowlingTeam: string | null;
  scoreboard: ScoreboardSnapshot | null;
}

export interface MatchesListResponse {
  matches: MatchListItem[];
}

export interface BatterScorecardRow {
  playerId: string;
  name: string;
  battingOrder: number;
  runs: number;
  balls: number;
  fours: number;
  sixes: number;
  strikeRate: number;
  isOut: boolean;
  dismissalType: string | null;
}

export interface BowlerScorecardRow {
  playerId: string;
  name: string;
  legalBalls: number;
  overs: string;
  runsConceded: number;
  wickets: number;
}

export interface InningsDetail {
  inningsNo: number;
  status: string;
  battingTeam: TeamSummary;
  bowlingTeam: TeamSummary;
  totalRuns: number;
  wickets: number;
  legalDeliveries: number;
  overs: string;
  runRate: number;
  target: number | null;
  strikerId: string | null;
  nonStrikerId: string | null;
  currentBowlerId: string | null;
  battingScorecard: BatterScorecardRow[];
  bowlingScorecard: BowlerScorecardRow[];
  currentOverDeliveries: BallEvent[];
}

export interface CycleResultSummary {
  cycle: number;
  winnerTeam: TeamSummary | null;
  resultSummary: string | null;
  endedAt: string | null;
}

export interface MatchDetailResponse {
  id: string;
  title: string;
  status: string;
  oversPerInnings: number;
  teamA: TeamSummary;
  teamB: TeamSummary;
  lastSeq: number;
  cycle: number | null;
  activeInningsNo: number | null;
  innings: InningsDetail[];
  latestCompletedCycle: CycleResultSummary | null;
}

export type WsConnectionState =
  | "connecting"
  | "connected"
  | "reconnecting"
  | "resynchronizing"
  | "disconnected";
