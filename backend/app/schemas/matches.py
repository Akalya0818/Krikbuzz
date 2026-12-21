from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class CommentaryPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source: Literal["template", "ai"]
    text: str


class ScoreboardSnapshot(BaseModel):
    runs: int
    wickets: int
    legalDeliveries: int
    overs: str
    runRate: float
    target: int | None = None


class BallEvent(BaseModel):
    type: Literal["ball"] = "ball"
    v: int = 1
    seq: int
    matchId: str
    cycle: int
    innings: int
    over: int
    ballInOver: int | None = None
    deliveryIndex: int
    isLegal: bool
    extraType: str | None = None
    runsBatter: int
    runsExtras: int
    totalRuns: int
    isWicket: bool
    dismissalType: str | None = None
    batterId: str
    batter: str
    nonStrikerId: str
    nonStriker: str
    bowlerId: str
    bowler: str
    battingTeam: str
    bowlingTeam: str
    scoreboard: ScoreboardSnapshot
    commentary: CommentaryPayload | None = None
    transition: str | None = None
    cycleResult: str | None = None
    createdAt: str


class BallsReplayResponse(BaseModel):
    balls: list[BallEvent]


class TeamSummary(BaseModel):
    id: str
    name: str
    shortCode: str


class MatchListItem(BaseModel):
    id: str
    title: str
    status: str
    oversPerInnings: int
    teamA: TeamSummary
    teamB: TeamSummary
    cycle: int | None = None
    innings: int | None = None
    lastSeq: int
    battingTeam: str | None = None
    bowlingTeam: str | None = None
    scoreboard: ScoreboardSnapshot | None = None


class MatchesListResponse(BaseModel):
    matches: list[MatchListItem]


class BatterScorecardRow(BaseModel):
    playerId: str
    name: str
    battingOrder: int
    runs: int
    balls: int
    fours: int
    sixes: int
    strikeRate: float
    isOut: bool
    dismissalType: str | None = None


class BowlerScorecardRow(BaseModel):
    playerId: str
    name: str
    legalBalls: int
    overs: str
    runsConceded: int
    wickets: int


class InningsDetail(BaseModel):
    inningsNo: int
    status: str
    battingTeam: TeamSummary
    bowlingTeam: TeamSummary
    totalRuns: int
    wickets: int
    legalDeliveries: int
    overs: str
    runRate: float
    target: int | None = None
    strikerId: str | None = None
    nonStrikerId: str | None = None
    currentBowlerId: str | None = None
    battingScorecard: list[BatterScorecardRow]
    bowlingScorecard: list[BowlerScorecardRow]
    currentOverDeliveries: list[BallEvent]


class CycleResultSummary(BaseModel):
    cycle: int
    winnerTeam: TeamSummary | None = None
    resultSummary: str | None = None
    endedAt: str | None = None


class MatchDetailResponse(BaseModel):
    id: str
    title: str
    status: str
    oversPerInnings: int
    teamA: TeamSummary
    teamB: TeamSummary
    lastSeq: int
    cycle: int | None = None
    activeInningsNo: int | None = None
    innings: list[InningsDetail]
    latestCompletedCycle: CycleResultSummary | None = None
