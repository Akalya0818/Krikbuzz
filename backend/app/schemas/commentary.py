from __future__ import annotations

from pydantic import BaseModel


class CommentaryEntry(BaseModel):
    seq: int
    text: str
    source: str
    model: str | None = None
    createdAt: str
    updatedAt: str


class CommentaryListResponse(BaseModel):
    matchId: str
    commentary: list[CommentaryEntry]


class CommentaryEnhanceResponse(BaseModel):
    matchId: str
    upgraded: int
    rejected: int
    commentary: list[CommentaryEntry]
