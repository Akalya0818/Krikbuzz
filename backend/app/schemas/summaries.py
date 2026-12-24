from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SummaryGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cycle: int | None = Field(default=None, ge=1)


class InningsSummaryResponse(BaseModel):
    matchId: str
    cycle: int
    inningsNo: int
    inningsId: str
    highlights: list[str] = Field(min_length=3, max_length=3)
    source: Literal["ai", "template"]
    model: str | None = None
    cached: bool = False
    fallbackReason: str | None = None
    createdAt: str
    overview: dict[str, Any]
    battingAnalysis: dict[str, Any]
    bowlingAnalysis: dict[str, Any]
    progression: dict[str, Any]
    turningPoints: list[dict[str, Any]]
    assessment: str


class InningsSummaryListResponse(BaseModel):
    matchId: str
    summaries: list[InningsSummaryResponse]
