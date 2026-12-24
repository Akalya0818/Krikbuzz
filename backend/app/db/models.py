from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'fan'"))

    __table_args__ = (
        CheckConstraint(
            "email = lower(btrim(email)) AND length(btrim(email)) > 3",
            name="email_normalized",
        ),
        CheckConstraint("char_length(btrim(name)) >= 1", name="name_non_empty"),
        CheckConstraint("role IN ('fan', 'admin')", name="role_valid"),
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )


class Team(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "teams"

    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    short_code: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)

    players: Mapped[list[Player]] = relationship(back_populates="team")

    __table_args__ = (
        CheckConstraint("char_length(btrim(name)) >= 1", name="name_non_empty"),
        CheckConstraint(
            "short_code = upper(btrim(short_code)) AND char_length(short_code) BETWEEN 2 AND 10",
            name="short_code_valid",
        ),
    )


class Player(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "players"

    team_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    player_role: Mapped[str] = mapped_column(String(24), nullable=False)
    batting_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    team: Mapped[Team] = relationship(back_populates="players")

    __table_args__ = (
        UniqueConstraint("team_id", "batting_order", name="uq_players_team_batting_order"),
        CheckConstraint(
            "player_role IN ('batter', 'bowler', 'all_rounder', 'wicketkeeper')",
            name="player_role_valid",
        ),
        CheckConstraint("batting_order BETWEEN 1 AND 15", name="batting_order_valid"),
        CheckConstraint("char_length(btrim(name)) >= 1", name="name_non_empty"),
    )


class Match(TimestampMixin, Base):
    __tablename__ = "matches"

    # External contract uses stable string identifiers such as "demo".
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    team_a_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
    )
    team_b_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
    )
    overs_per_innings: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        server_default=text("20"),
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'scheduled'"),
    )
    # Monotonic match-level sequence counter; NEVER resets across cycles.
    next_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))

    __table_args__ = (
        CheckConstraint("char_length(btrim(id)) >= 1", name="id_non_empty"),
        CheckConstraint("team_a_id <> team_b_id", name="distinct_teams"),
        CheckConstraint("overs_per_innings BETWEEN 1 AND 50", name="overs_range"),
        CheckConstraint("status IN ('scheduled', 'live', 'completed')", name="status_valid"),
        CheckConstraint("next_seq >= 0", name="next_seq_non_negative"),
    )


class MatchCycle(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "match_cycles"

    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cycle_number: Mapped[int] = mapped_column(Integer, nullable=False)
    seed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'active'"),
    )
    winner_team_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=True,
    )
    result_summary: Mapped[str | None] = mapped_column(String(240), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("match_id", "cycle_number", name="uq_match_cycles_match_number"),
        CheckConstraint("cycle_number >= 1", name="cycle_number_positive"),
        CheckConstraint("status IN ('active', 'completed')", name="status_valid"),
        CheckConstraint(
            "(status = 'completed' AND ended_at IS NOT NULL) "
            "OR (status = 'active' AND ended_at IS NULL)",
            name="ended_at_matches_status",
        ),
        # Eliminates circular FK matches.active_cycle_id; allows at most 1 active cycle/match.
        Index(
            "uq_match_cycles_one_active",
            "match_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )


class Innings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "innings"

    cycle_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("match_cycles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    innings_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    batting_team_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bowling_team_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
    )
    total_runs: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    wickets: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    legal_deliveries: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    target_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'pending'"),
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("cycle_id", "innings_no", name="uq_innings_cycle_number"),
        CheckConstraint("innings_no IN (1, 2)", name="innings_no_valid"),
        CheckConstraint("batting_team_id <> bowling_team_id", name="distinct_teams"),
        CheckConstraint("total_runs >= 0", name="total_runs_non_negative"),
        CheckConstraint("wickets BETWEEN 0 AND 10", name="wickets_range"),
        CheckConstraint("legal_deliveries >= 0", name="legal_deliveries_non_negative"),
        CheckConstraint("target_runs IS NULL OR target_runs >= 1", name="target_positive"),
        CheckConstraint("status IN ('pending', 'in_progress', 'completed')", name="status_valid"),
        CheckConstraint(
            "(status = 'completed' AND completed_at IS NOT NULL) "
            "OR (status <> 'completed' AND completed_at IS NULL)",
            name="completed_at_matches_status",
        ),
        Index(
            "uq_innings_one_active",
            "cycle_id",
            unique=True,
            postgresql_where=text("status = 'in_progress'"),
        ),
    )


class Delivery(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "deliveries"

    # Authoritative ball history — NEVER deleted for storage limits.
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cycle_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("match_cycles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    innings_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("innings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # 1-indexed monotonic count across ALL deliveries (legal + illegal) within the innings.
    delivery_index: Mapped[int] = mapped_column(Integer, nullable=False)
    # 1-indexed over number (over 1 = balls 0.1..0.6).
    over_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Legal ball ordinal within the over (1..6). Strictly NULL for wides/no-balls.
    ball_in_over: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    is_legal: Mapped[bool] = mapped_column(Boolean, nullable=False)
    extra_type: Mapped[str | None] = mapped_column(String(16), nullable=True)

    runs_batter: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    runs_extras: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    total_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))

    is_wicket: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    dismissal_type: Mapped[str | None] = mapped_column(String(24), nullable=True)

    batter_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT"),
        nullable=False,
    )
    non_striker_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bowler_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dismissed_player_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT"),
        nullable=True,
    )

    post_runs: Mapped[int] = mapped_column(Integer, nullable=False)
    post_wickets: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    post_legal_balls: Mapped[int] = mapped_column(Integer, nullable=False)
    rng_state: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        # Unique B-tree index starts with (match_id, seq) for fast ascending replay scans.
        UniqueConstraint("match_id", "seq", name="uq_deliveries_match_seq"),
        UniqueConstraint("innings_id", "delivery_index", name="uq_deliveries_innings_index"),
        Index("ix_deliveries_innings_over", "innings_id", "over_no", "delivery_index"),
        CheckConstraint("seq >= 1", name="seq_positive"),
        CheckConstraint("delivery_index >= 1", name="delivery_index_positive"),
        CheckConstraint("over_no >= 1", name="over_no_positive"),
        CheckConstraint(
            "(is_legal = true AND ball_in_over BETWEEN 1 AND 6) "
            "OR (is_legal = false AND ball_in_over IS NULL)",
            name="ball_in_over_matches_legality",
        ),
        CheckConstraint(
            "extra_type IS NULL OR extra_type IN ('wide', 'no_ball', 'bye', 'leg_bye')",
            name="extra_type_valid",
        ),
        CheckConstraint(
            "(is_legal = true AND (extra_type IS NULL OR extra_type IN ('bye', 'leg_bye'))) "
            "OR (is_legal = false AND extra_type IN ('wide', 'no_ball'))",
            name="extra_type_matches_legality",
        ),
        CheckConstraint("runs_batter >= 0", name="runs_batter_non_negative"),
        CheckConstraint("runs_extras >= 0", name="runs_extras_non_negative"),
        CheckConstraint("total_runs >= 0", name="total_runs_non_negative"),
        CheckConstraint("runs_batter + runs_extras = total_runs", name="runs_sum_consistent"),
        CheckConstraint(
            "(is_wicket = true AND dismissal_type IS NOT NULL AND dismissed_player_id IS NOT NULL) "
            "OR (is_wicket = false AND dismissal_type IS NULL AND dismissed_player_id IS NULL)",
            name="wicket_fields_consistent",
        ),
        CheckConstraint(
            "dismissal_type IS NULL OR dismissal_type IN "
            "('bowled', 'caught', 'lbw', 'run_out', 'stumped', 'hit_wicket')",
            name="dismissal_type_valid",
        ),
        CheckConstraint("batter_id <> non_striker_id", name="distinct_batters"),
        CheckConstraint("post_runs >= 0", name="post_runs_non_negative"),
        CheckConstraint("post_wickets BETWEEN 0 AND 10", name="post_wickets_range"),
        CheckConstraint("post_legal_balls >= 0", name="post_legal_balls_non_negative"),
    )


class OverSummary(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "over_summaries"

    innings_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("innings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    over_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    bowler_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT"),
        nullable=False,
    )
    runs_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    wickets: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    legal_balls: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    is_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("innings_id", "over_no", name="uq_over_summaries_innings_over"),
        CheckConstraint("over_no >= 1", name="over_no_positive"),
        CheckConstraint("runs_total >= 0", name="runs_total_non_negative"),
        CheckConstraint("wickets BETWEEN 0 AND 6", name="wickets_range"),
        CheckConstraint("legal_balls BETWEEN 0 AND 6", name="legal_balls_range"),
        CheckConstraint(
            "(is_complete = true AND legal_balls = 6) OR (is_complete = false AND legal_balls < 6)",
            name="completion_matches_legal_balls",
        ),
    )


class Prediction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "predictions"

    # Normalized: innings_id uniquely determines cycle_id, innings_no, and match_id.
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    innings_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("innings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    over_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    bucket: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'pending'"),
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id", "innings_id", "over_no", name="uq_predictions_user_innings_over"
        ),
        Index("ix_predictions_innings_over_status", "innings_id", "over_no", "status"),
        CheckConstraint("over_no >= 1", name="over_no_positive"),
        CheckConstraint("bucket IN ('0-5', '6-10', '11+')", name="bucket_valid"),
        CheckConstraint("status IN ('pending', 'settled', 'void')", name="status_valid"),
    )


class PredictionSettlement(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "prediction_settlements"

    prediction_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("predictions.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    actual_runs: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_bucket: Mapped[str] = mapped_column(String(8), nullable=False)
    points: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_exact: Mapped[bool] = mapped_column(Boolean, nullable=False)

    __table_args__ = (
        CheckConstraint("actual_runs >= 0", name="actual_runs_non_negative"),
        CheckConstraint("actual_bucket IN ('0-5', '6-10', '11+')", name="actual_bucket_valid"),
        CheckConstraint("points IN (0, 3, 10)", name="points_valid"),
        CheckConstraint(
            "(is_exact = true AND points = 10) OR (is_exact = false AND points IN (0, 3))",
            name="exact_matches_points",
        ),
    )


class ChatMessage(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "chat_messages"

    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    text: Mapped[str] = mapped_column(String(500), nullable=False)
    moderation_status: Mapped[str] = mapped_column(String(16), nullable=False)
    moderation_reason: Mapped[str | None] = mapped_column(String(240), nullable=True)

    __table_args__ = (
        Index("ix_chat_messages_match_created", "match_id", "created_at"),
        CheckConstraint("char_length(btrim(text)) BETWEEN 1 AND 500", name="text_length"),
        CheckConstraint(
            "moderation_status IN ('approved', 'rejected', 'pending')",
            name="moderation_status_valid",
        ),
    )


class AIJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_jobs"

    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'pending'"),
    )
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("3")
    )
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index(
            "ix_ai_jobs_pending_poll",
            "status",
            "next_run_at",
            postgresql_where=text("status IN ('pending', 'failed')"),
        ),
        CheckConstraint("kind IN ('commentary_batch', 'innings_summary')", name="kind_valid"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed', 'dead_letter')",
            name="status_valid",
        ),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
        CheckConstraint("attempts <= max_attempts", name="attempts_within_max"),
    )


class AICommentary(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_commentary"

    # One authoritative row per delivery. Initial template row is UPDATED in place
    # to source='ai' once validated LLM output arrives (UNIQUE never blocks upgrade).
    delivery_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("deliveries.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)

    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="uq_ai_commentary_match_seq"),
        CheckConstraint("seq >= 1", name="seq_positive"),
        CheckConstraint("char_length(btrim(text)) > 0", name="text_non_empty"),
        CheckConstraint("source IN ('template', 'ai')", name="source_valid"),
        CheckConstraint(
            "(source = 'ai' AND model IS NOT NULL) OR (source = 'template')",
            name="ai_requires_model",
        ),
    )


class InningsSummary(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "innings_summaries"

    innings_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("innings.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    highlights: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(highlights) = 'array' AND jsonb_array_length(highlights) = 3",
            name="highlights_exactly_three",
        ),
        CheckConstraint("source IN ('template', 'ai')", name="source_valid"),
        CheckConstraint(
            "(source = 'ai' AND model IS NOT NULL) OR (source = 'template')",
            name="ai_requires_model",
        ),
    )


class WSOutbox(CreatedAtMixin, Base):
    __tablename__ = "ws_outbox"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    # Non-ball events may have seq=NULL without disturbing strict ascending ball ordering.
    seq: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    next_retry_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    __table_args__ = (
        CheckConstraint("seq IS NULL OR seq >= 1", name="seq_positive_when_set"),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint(
            "event_type IN ("
            "'ball', 'commentary', 'chat', 'leaderboard', "
            "'prediction_settled', 'innings_summary'"
            ")",
            name="event_type_valid",
        ),
        CheckConstraint(
            "event_type <> 'ball' OR seq IS NOT NULL",
            name="ball_event_requires_seq",
        ),
        Index(
            "uq_ws_outbox_ball_match_seq",
            "match_id",
            "seq",
            unique=True,
            postgresql_where=text("event_type = 'ball'"),
        ),
        # Partial index for unpublished polling strictly ordered per match in ascending seq order.
        Index(
            "ix_ws_outbox_unpublished_poll",
            "match_id",
            text("seq ASC NULLS LAST"),
            "id",
            postgresql_where=text("published_at IS NULL"),
        ),
    )


class PushSubscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Browser Web Push subscription bound strictly to one authenticated user."""

    __tablename__ = "push_subscriptions"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(Text, nullable=False)
    auth: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (
        Index("ix_push_subscriptions_user_enabled", "user_id", "enabled"),
        CheckConstraint("char_length(btrim(endpoint)) >= 10", name="endpoint_non_empty"),
        CheckConstraint("char_length(btrim(p256dh)) >= 10", name="p256dh_non_empty"),
        CheckConstraint("char_length(btrim(auth)) >= 8", name="auth_non_empty"),
    )


class NotificationPreference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Server-side per-user notification preferences (enforced by worker, not just UI)."""

    __tablename__ = "notification_preferences"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    wickets: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    innings_complete: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    match_complete: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    muted_matches: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )


class NotificationJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Idempotent durable push delivery job per (subscription, authoritative event)."""

    __tablename__ = "notification_jobs"

    subscription_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("push_subscriptions.id", ondelete="CASCADE"),
        nullable=False,
    )
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'pending'")
    )
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("3")
    )
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index(
            "ix_notification_jobs_pending_poll",
            "status",
            "next_run_at",
            postgresql_where=text("status IN ('pending', 'failed')"),
        ),
        CheckConstraint(
            "event_kind IN ('wicket', 'innings_complete', 'match_complete')",
            name="event_kind_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'dead_letter')",
            name="status_valid",
        ),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
    )
