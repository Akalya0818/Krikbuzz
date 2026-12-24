export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: string;
}

export interface AuthResponse {
  token: string;
  user: AuthUser;
}

export type PredictionBucket = "0-5" | "6-10" | "11+";
export type PredictionStatus = "pending" | "settled" | "void";

export interface PredictionCreatePayload {
  innings: 1 | 2;
  over: number;
  bucket: PredictionBucket;
  cycle: number;
}

export interface PredictionItem {
  id: string;
  matchId: string;
  cycle: number;
  innings: number;
  over: number;
  bucket: PredictionBucket;
  status: PredictionStatus;
  actualRuns: number | null;
  actualBucket: PredictionBucket | null;
  points: number | null;
  createdAt: string;
  settledAt: string | null;
}

export interface MyPredictionsResponse {
  predictions: PredictionItem[];
}

export interface LeaderboardEntry {
  rank: number;
  userId: string;
  name: string;
  totalPoints: number;
  exactHits: number;
  adjacentHits: number;
  settledCount: number;
  cyclePoints: Record<string, number>;
  lastSettledAt: string | null;
}

export interface LeaderboardResponse {
  matchId: string;
  rankingMode: "sequential_tiebreak";
  entries: LeaderboardEntry[];
}

export interface ChatMessageItem {
  id: string;
  matchId: string;
  userId: string;
  name: string;
  text: string;
  createdAt: string;
}

export interface ChatHistoryResponse {
  matchId: string;
  messages: ChatMessageItem[];
}

export interface PredictionSettledEvent {
  type: "prediction_settled";
  v: number;
  matchId: string;
  cycle: number;
  innings: number;
  over: number;
  actualRuns: number;
  actualBucket: PredictionBucket;
  settledCount: number;
  seq: number;
  createdAt: string;
}

export interface LeaderboardWsEvent {
  type: "leaderboard";
  v: number;
  matchId: string;
  cycle: number;
  innings: number;
  over: number;
  seq: number;
  entries: LeaderboardEntry[];
  createdAt: string;
}
