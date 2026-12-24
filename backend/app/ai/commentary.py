from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BallContextPacket(BaseModel):
    """Bounded, verified context derived strictly from committed PostgreSQL match rows."""

    model_config = ConfigDict(extra="forbid")

    seq: int = Field(ge=1)
    matchId: str
    cycle: int = Field(ge=1)
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=1)
    ballInOver: int | None = None
    isLegal: bool
    extraType: str | None = None
    runsBatter: int = Field(ge=0)
    runsExtras: int = Field(ge=0)
    totalRuns: int = Field(ge=0)
    isWicket: bool
    dismissalType: str | None = None
    batter: str
    nonStriker: str
    bowler: str
    dismissedPlayer: str | None = None
    battingTeam: str
    bowlingTeam: str
    postRuns: int = Field(ge=0)
    postWickets: int = Field(ge=0, le=10)
    oversDisplay: str
    targetRuns: int | None = None


class CommentaryLineOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq: int = Field(ge=1)
    text: str = Field(min_length=5, max_length=240)


class CommentaryBatchOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lines: list[CommentaryLineOutput] = Field(min_length=1, max_length=12)


COMMENTARY_SYSTEM_PROMPT = (
    "You are a concise, factual cricket ball-by-ball commentator. "
    "You will receive a JSON array of verified ball context packets. "
    "Write EXACTLY ONE energetic, natural commentary sentence (max 220 chars) per input ball, "
    "preserving each ball's exact 'seq'. "
    "STRICT FACTUAL RULES: "
    "Use ONLY player names, team names, scores, overs, extras, and wickets present in that "
    "ball's packet. NEVER invent players, scores, boundaries, sixes, wides, no-balls, byes, "
    "leg-byes, or wickets. If isWicket is false, do NOT imply a dismissal. If runsBatter is "
    "not 6, do NOT mention a six. If runsBatter < 4 and totalRuns < 4, do NOT mention a four "
    'or boundary. Respond ONLY with JSON: {"lines": [{"seq": <int>, "text": "..."}]}.'
)


def build_deterministic_commentary(ctx: BallContextPacket) -> str:
    """Safe factual fallback commentary derived solely from verified delivery data."""
    label = (
        f"{ctx.over - 1}.{ctx.ballInOver}"
        if ctx.isLegal and ctx.ballInOver is not None
        else f"{ctx.over}.x"
    )
    if ctx.isWicket:
        who = ctx.dismissedPlayer or ctx.batter
        kind = (ctx.dismissalType or "out").replace("_", " ")
        if ctx.dismissalType == "run_out":
            return (
                f"{label}: WICKET! {who} is run out! "
                f"{ctx.battingTeam} {ctx.postRuns}/{ctx.postWickets}."
            )
        return (
            f"{label}: WICKET! {who} departs ({kind}) off {ctx.bowler}! "
            f"{ctx.battingTeam} {ctx.postRuns}/{ctx.postWickets}."
        )
    if ctx.extraType == "wide":
        extra_note = f"{ctx.totalRuns} wides" if ctx.totalRuns > 1 else "Wide ball"
        return f"{label}: {extra_note} from {ctx.bowler} to {ctx.batter}."
    if ctx.extraType == "no_ball":
        if ctx.runsBatter > 0:
            return (
                f"{label}: No ball from {ctx.bowler}, {ctx.batter} hits "
                f"{ctx.runsBatter} ({ctx.totalRuns} total)."
            )
        return f"{label}: No ball called against {ctx.bowler} to {ctx.batter}."
    if ctx.extraType == "bye":
        unit = "bye" if ctx.totalRuns == 1 else "byes"
        return f"{label}: {ctx.totalRuns} {unit} taken with {ctx.batter} facing {ctx.bowler}."
    if ctx.extraType == "leg_bye":
        unit = "leg bye" if ctx.totalRuns == 1 else "leg byes"
        return f"{label}: {ctx.totalRuns} {unit} taken off {ctx.bowler}."
    if ctx.runsBatter == 6:
        return f"{label}: SIX! {ctx.batter} launches {ctx.bowler} over the ropes!"
    if ctx.runsBatter == 4:
        return f"{label}: FOUR! {ctx.batter} finds the boundary off {ctx.bowler}."
    if ctx.runsBatter == 0:
        return f"{label}: Dot ball, {ctx.bowler} keeps {ctx.batter} quiet."
    unit = "run" if ctx.runsBatter == 1 else "runs"
    return f"{label}: {ctx.batter} takes {ctx.runsBatter} {unit} off {ctx.bowler}."


_SIX_RE = re.compile(r"\b(six|sixes|maximum|over the ropes|cleared the ropes)\b", re.IGNORECASE)
_FOUR_RE = re.compile(r"\b(four|fours|boundary|boundaries|to the ropes)\b", re.IGNORECASE)
_WICKET_CLAIM_RE = re.compile(
    r"\b("
    r"wicket|wickets|dismissed|departs|clean bowled|bowled him|caught behind|caught by|"
    r"lbw|stumped|run out|hit wicket|given out|is out|takes a wicket|loses his wicket|gone!"
    r")\b",
    re.IGNORECASE,
)
_NO_BALL_RE = re.compile(r"\bno[- ]ball\b", re.IGNORECASE)
_WIDE_RE = re.compile(r"\bwide(s)?\b", re.IGNORECASE)
_LEG_BYE_RE = re.compile(r"\bleg[- ]bye(s)?\b", re.IGNORECASE)
_BYE_RE = re.compile(r"(?<!leg )(?<!leg-)\bbye(s)?\b", re.IGNORECASE)
_SCORE_RE = re.compile(r"\b(\d{1,3})\s*/\s*(\d{1,2})\b")
_OVER_RE = re.compile(r"\b(\d{1,2})\.([0-6])\b")
_RUN_NUM_RE = re.compile(r"\b(\d{1,3})\s+runs?\b", re.IGNORECASE)
_DISMISSAL_TERMS: dict[str, re.Pattern[str]] = {
    "bowled": re.compile(r"\bbowled\b", re.IGNORECASE),
    "caught": re.compile(r"\bcaught\b", re.IGNORECASE),
    "lbw": re.compile(r"\blbw\b", re.IGNORECASE),
    "run_out": re.compile(r"\brun[- ]out\b", re.IGNORECASE),
    "stumped": re.compile(r"\bstumped\b", re.IGNORECASE),
    "hit_wicket": re.compile(r"\bhit[- ]wicket\b", re.IGNORECASE),
}
_SAFE_CAPITALIZED_PAIRS = {
    "dot ball",
    "wide ball",
    "no ball",
    "leg bye",
    "leg byes",
    "clean bowled",
    "run out",
    "hit wicket",
    "power play",
    "free hit",
    "cover drive",
    "straight drive",
    "pull shot",
    "cut shot",
    "deccan strikers",
    "coastal falcons",
}
_CAP_PAIR_RE = re.compile(r"\b([A-Z][a-z]{2,}\s+[A-Z][a-z]{2,})\b")


def validate_commentary_grounding(
    text: str,
    ctx: BallContextPacket,
    *,
    squad_names: set[str] | None = None,
) -> tuple[bool, str | None]:
    """Reject hallucinated outcomes, wrong stats/scores, or uninvolved/invented player names."""
    cleaned = text.strip()
    if len(cleaned) < 5 or len(cleaned) > 240:
        return False, "invalid_length"
    if any(ord(c) < 32 or ord(c) == 127 for c in cleaned):
        return False, "control_chars"

    # 1. Outcome / boundary claims
    if _SIX_RE.search(cleaned) and ctx.runsBatter != 6:
        return False, "hallucinated_six"
    if _FOUR_RE.search(cleaned) and ctx.runsBatter < 4 and ctx.totalRuns < 4:
        return False, "hallucinated_boundary"

    # 2. Wicket & dismissal type claims
    if _WICKET_CLAIM_RE.search(cleaned) and not ctx.isWicket:
        return False, "hallucinated_wicket"
    if ctx.isWicket and ctx.dismissalType:
        for dtype, pat in _DISMISSAL_TERMS.items():
            if dtype != ctx.dismissalType and pat.search(cleaned):
                # Avoid flagging benign "bowled" wording if dismissal is not bowled only when
                # clearly used as a dismissal claim; strict check rejects wrong dismissal label.
                if (
                    dtype == "bowled"
                    and "bowler" in cleaned.lower()
                    and "bowled " not in cleaned.lower()
                ):
                    continue
                return False, f"wrong_dismissal_{dtype}"

    # 3. Extras claims
    if _NO_BALL_RE.search(cleaned) and ctx.extraType != "no_ball":
        return False, "hallucinated_no_ball"
    if _WIDE_RE.search(cleaned) and ctx.extraType != "wide":
        return False, "hallucinated_wide"
    if _LEG_BYE_RE.search(cleaned) and ctx.extraType != "leg_bye":
        return False, "hallucinated_leg_bye"
    if _BYE_RE.search(cleaned) and ctx.extraType != "bye":
        return False, "hallucinated_bye"

    # 4. Score & over claims
    for m in _SCORE_RE.finditer(cleaned):
        runs_val, wkts_val = int(m.group(1)), int(m.group(2))
        if (runs_val, wkts_val) != (ctx.postRuns, ctx.postWickets):
            return False, "hallucinated_score"

    allowed_overs = {ctx.oversDisplay}
    if ctx.isLegal and ctx.ballInOver is not None:
        allowed_overs.add(f"{ctx.over - 1}.{ctx.ballInOver}")
    for m in _OVER_RE.finditer(cleaned):
        if m.group(0) not in allowed_overs:
            return False, "hallucinated_over"

    allowed_runs = {ctx.runsBatter, ctx.runsExtras, ctx.totalRuns, ctx.postRuns}
    if ctx.targetRuns is not None:
        allowed_runs.add(ctx.targetRuns)
    for m in _RUN_NUM_RE.finditer(cleaned):
        if int(m.group(1)) not in allowed_runs:
            return False, "hallucinated_run_count"

    # 5. Player-name hallucination check (uninvolved squad members + unknown capitalized pairs)
    allowed_names = {
        ctx.batter.lower(),
        ctx.nonStriker.lower(),
        ctx.bowler.lower(),
        ctx.battingTeam.lower(),
        ctx.bowlingTeam.lower(),
    }
    if ctx.dismissedPlayer:
        allowed_names.add(ctx.dismissedPlayer.lower())

    lowered = cleaned.lower()
    if squad_names:
        for name in squad_names:
            nl = name.lower()
            if nl in allowed_names:
                continue
            if re.search(rf"\b{re.escape(nl)}\b", lowered):
                return False, f"uninvolved_player:{name}"

    for m in _CAP_PAIR_RE.finditer(cleaned):
        pair = m.group(1).lower()
        if pair not in allowed_names and pair not in _SAFE_CAPITALIZED_PAIRS:
            return False, f"unknown_proper_noun:{m.group(1)}"

    return True, None


def build_ball_context_from_payload(
    *,
    seq: int,
    match_id: str,
    cycle: int,
    innings: int,
    over: int,
    ball_in_over: int | None,
    is_legal: bool,
    extra_type: str | None,
    runs_batter: int,
    runs_extras: int,
    total_runs: int,
    is_wicket: bool,
    dismissal_type: str | None,
    batter: str,
    non_striker: str,
    bowler: str,
    dismissed_player: str | None,
    batting_team: str,
    bowling_team: str,
    post_runs: int,
    post_wickets: int,
    overs_display: str,
    target_runs: int | None,
) -> BallContextPacket:
    return BallContextPacket(
        seq=seq,
        matchId=match_id,
        cycle=cycle,
        innings=innings,
        over=over,
        ballInOver=ball_in_over,
        isLegal=is_legal,
        extraType=extra_type,
        runsBatter=runs_batter,
        runsExtras=runs_extras,
        totalRuns=total_runs,
        isWicket=is_wicket,
        dismissalType=dismissal_type,
        batter=batter,
        nonStriker=non_striker,
        bowler=bowler,
        dismissedPlayer=dismissed_player,
        battingTeam=batting_team,
        bowlingTeam=bowling_team,
        postRuns=post_runs,
        postWickets=post_wickets,
        oversDisplay=overs_display,
        targetRuns=target_runs,
    )


def serialize_batch_prompt(packets: list[BallContextPacket]) -> str:
    import json

    items: list[dict[str, Any]] = [p.model_dump() for p in packets]
    return json.dumps(items, ensure_ascii=False)
