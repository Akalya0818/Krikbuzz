export type CommentarySource = "ai" | "template";

export interface CommentaryEntry {
  seq: number;
  text: string;
  source: CommentarySource | string;
  model: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface CommentaryListResponse {
  matchId: string;
  commentary: CommentaryEntry[];
}

export interface CommentaryWsEvent {
  type: "commentary";
  v: number;
  matchId: string;
  seq: number;
  source: CommentarySource;
  model: string | null;
  text: string;
  createdAt: string;
}

export interface AskRequestPayload {
  question: string;
}

export interface AskResponse {
  answer: string;
  verified: boolean;
  supported: boolean;
  evidence: Record<string, unknown>;
}

export type SummarySource = "ai" | "template";

export interface SummaryOverview {
  matchId?: string;
  cycle?: number;
  inningsNo?: number;
  battingTeam?: string;
  bowlingTeam?: string;
  totalRuns?: number;
  wickets?: number;
  legalDeliveries?: number;
  overs?: string;
  runRate?: number;
  extras?: number;
  fours?: number;
  sixes?: number;
  target?: number | null;
  resultSummary?: string | null;
}

export interface SummaryTopBatter {
  name: string;
  battingOrder?: number;
  runs: number;
  balls: number;
  fours?: number;
  sixes?: number;
  strikeRate?: number;
  isOut?: boolean;
  dismissalType?: string | null;
}

export interface SummaryTopBowler {
  name: string;
  legalBalls?: number;
  overs: string;
  maidens?: number;
  runsConceded: number;
  wickets: number;
  economy?: number;
}

export interface SummaryTurningPoint {
  type?: string;
  description: string;
  over?: number | string;
}

export interface SummaryPhase {
  oversRange: string;
  runs: number;
  wickets: number;
  legalBalls: number;
  runRate: number;
}

export interface InningsSummaryResponse {
  matchId: string;
  cycle: number;
  inningsNo: number;
  inningsId: string;
  highlights: string[];
  source: SummarySource;
  model: string | null;
  cached: boolean;
  fallbackReason: string | null;
  createdAt: string;
  overview: SummaryOverview;
  battingAnalysis: {
    topPerformers?: SummaryTopBatter[];
    lowerOrderContributions?: SummaryTopBatter[];
    allBatters?: SummaryTopBatter[];
    partnerships?: Array<{
      wicketNo?: number;
      batters: string[];
      runs: number;
      balls: number;
      unbroken?: boolean;
    }>;
    highestPartnership?: {
      batters: string[];
      runs: number;
      balls: number;
    } | null;
  };
  bowlingAnalysis: {
    bestPerformers?: SummaryTopBowler[];
    allBowlers?: SummaryTopBowler[];
  };
  progression: {
    phases?: Record<string, SummaryPhase>;
    overByOver?: Array<{
      over: number;
      bowler: string;
      runs: number;
      wickets: number;
      legalBalls: number;
    }>;
    fallOfWickets?: Array<{
      wicketNo: number;
      batter: string;
      bowler: string;
      dismissalType: string | null;
      runs: number;
      over: string;
    }>;
  };
  turningPoints: SummaryTurningPoint[];
  assessment: string;
}

export interface InningsSummaryListResponse {
  matchId: string;
  summaries: InningsSummaryResponse[];
}
