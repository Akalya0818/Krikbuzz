from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BucketType = Literal["0-5", "6-10", "11+"]


class PredictionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    innings: Literal[1, 2]
    over: int = Field(ge=1, le=50)
    bucket: BucketType
    # Optional stale-cycle guard (first-party frontend MUST always send cycle).
    cycle: int | None = Field(default=None, ge=1)


class PredictionItem(BaseModel):
    id: str
    matchId: str
    cycle: int
    innings: int
    over: int
    bucket: BucketType
    status: Literal["pending", "settled", "void"]
    actualRuns: int | None = None
    actualBucket: BucketType | None = None
    points: int | None = None
    createdAt: str
    settledAt: str | None = None


class MyPredictionsResponse(BaseModel):
    predictions: list[PredictionItem]


class LeaderboardEntry(BaseModel):
    rank: int
    userId: str
    name: str
    totalPoints: int
    exactHits: int
    adjacentHits: int
    settledCount: int
    cyclePoints: dict[str, int]
    lastSettledAt: str | None = None


class LeaderboardResponse(BaseModel):
    matchId: str
    rankingMode: Literal["sequential_tiebreak"] = "sequential_tiebreak"
    entries: list[LeaderboardEntry]
