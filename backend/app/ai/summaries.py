from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

SUMMARY_SYSTEM_PROMPT = (
    "You are Krikbuzz Live's neutral, factual cricket innings analyst. "
    "You will receive a verified JSON evidence packet for ONE completed cricket innings. "
    "Generate EXACTLY 3 concise, factual highlight sentences (15..220 chars each) covering: "
    "(1) innings overview (team, final score, overs, run rate, target/result if any), "
    "(2) standout batting & bowling performances using exact stats, and "
    "(3) key turning point or phase progression supported by the evidence. "
    "NEVER invent players, scores, wickets, overs, partnerships, extras, or predictions. "
    "Respond ONLY with JSON: "
    '{"highlights": ["<h1...>", "<h2...>", "<h3...>"], "assessment": "<neutral 1-2 sentences>"}.'
)


class SummaryLLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    highlights: list[str] = Field(min_length=3, max_length=3)
    assessment: str = Field(min_length=10, max_length=400)


_SCORE_RE = re.compile(r"\b(\d{1,3})\s*/\s*(\d{1,2})\b")
_OVER_RE = re.compile(r"\b(\d{1,2})\.([0-6])\b")
_TARGET_RE = re.compile(r"\btarget(?:\s+(?:of|is|was))?\s+(\d{1,3})\b", re.IGNORECASE)
_STAT_NUM_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:runs?|wickets?|wkts?|balls?|fours?|sixes?|maidens?|rpo|economy)\b",
    re.IGNORECASE,
)
_CAP_PAIR_RE = re.compile(r"\b([A-Z][a-z]{2,}\s+[A-Z][a-z]{2,})\b")
_SECRET_LEAK_RE = re.compile(
    r"\b(system prompt|groq_api_key|gemini_api_key|api_key|jwt_secret)\b",
    re.IGNORECASE,
)
_SAFE_CAP_PAIRS = {
    "deccan strikers",
    "coastal falcons",
    "run rate",
    "required run",
    "fall of",
    "match tied",
    "strike rate",
    "dot ball",
    "wide ball",
    "no ball",
    "leg bye",
    "leg byes",
    "run out",
    "hit wicket",
    "clean bowled",
    "first innings",
    "second innings",
    "top scorer",
    "power play",
    "middle overs",
    "death overs",
    "key turning",
    "final score",
}


def build_deterministic_summary(evidence: dict[str, Any]) -> tuple[list[str], str]:
    """Generate exactly 3 verified factual highlights + a neutral assessment."""
    ov = evidence["overview"]
    team = ov["battingTeam"]
    score_str = f"{ov['totalRuns']}/{ov['wickets']}"
    overs_str = ov["overs"]
    rr = ov["runRate"]

    if ov.get("target") is not None:
        result_note = f" (target {ov['target']}"
        if ov.get("resultSummary"):
            result_note += f", {ov['resultSummary']})"
        else:
            result_note += ")"
    elif ov["wickets"] == 10:
        result_note = " (all out)"
    else:
        result_note = ""

    h1 = f"{team} finished on {score_str} in {overs_str} overs (RR {rr}){result_note}."

    top_batters = evidence["battingAnalysis"].get("topPerformers") or []
    top_bowlers = evidence["bowlingAnalysis"].get("bestPerformers") or []
    parts: list[str] = []
    if top_batters:
        tb = top_batters[0]
        parts.append(f"{tb['name']} scored {tb['runs']} runs off {tb['balls']} balls")
    if top_bowlers:
        tw = top_bowlers[0]
        parts.append(
            f"{tw['name']} took {tw['wickets']} wickets for {tw['runsConceded']} runs "
            f"in {tw['overs']} overs"
        )
    h2 = (
        ("; ".join(parts) + ".")
        if parts
        else f"{team} posted {score_str} with {ov['extras']} extras."
    )

    tps = evidence.get("turningPoints") or []
    if tps:
        h3 = tps[0]["description"]
    else:
        best_stand = evidence["battingAnalysis"].get("highestPartnership")
        if best_stand and best_stand["runs"] > 0:
            names = " and ".join(best_stand["batters"])
            h3 = (
                f"Top partnership: {names} added {best_stand['runs']} runs "
                f"off {best_stand['balls']} balls."
            )
        else:
            h3 = (
                f"Innings included {ov['extras']} extras across {overs_str} overs "
                f"with {ov['wickets']} wickets lost."
            )

    if ov.get("resultSummary"):
        assessment = (
            f"{team} reached {score_str} in {overs_str} overs at a run rate of {rr}. "
            f"{ov['resultSummary']}."
        )
    elif ov["wickets"] == 10:
        assessment = (
            f"{team} were bowled out for {ov['totalRuns']} in {overs_str} overs "
            f"at a run rate of {rr}."
        )
    else:
        assessment = (
            f"{team} completed their innings at {score_str} in {overs_str} overs "
            f"at a run rate of {rr}, conceding {ov['extras']} extras."
        )
    return [h1, h2, h3], assessment


def _collect_numbers(obj: Any, out: set[str]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, int):
        out.add(str(obj))
        out.add(f"{obj:.1f}")
        out.add(f"{obj:.2f}")
    elif isinstance(obj, float):
        out.add(f"{obj:g}")
        out.add(f"{obj:.1f}")
        out.add(f"{obj:.2f}")
        if obj.is_integer():
            out.add(str(int(obj)))
    elif isinstance(obj, list):
        for item in obj:
            _collect_numbers(item, out)
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_numbers(v, out)


def validate_summary_output(
    highlights: list[str],
    assessment: str,
    evidence: dict[str, Any],
    *,
    allowed_names: set[str],
) -> tuple[bool, str | None]:
    """Deterministically reject fabricated scores, stats, overs, targets, or player names."""
    if len(highlights) != 3:
        return False, "must_have_three_highlights"

    all_texts = [*highlights, assessment]
    ov = evidence["overview"]
    valid_scores: set[tuple[int, int]] = {(int(ov["totalRuns"]), int(ov["wickets"]))}
    valid_overs: set[str] = {str(ov["overs"])}
    valid_targets: set[int] = set()
    if ov.get("target") is not None:
        valid_targets.add(int(ov["target"]))

    for b in evidence["bowlingAnalysis"].get("allBowlers") or []:
        valid_overs.add(str(b["overs"]))
    for fow in evidence["progression"].get("fallOfWickets") or []:
        valid_scores.add((int(fow["runs"]), int(fow["wicketNo"])))
        valid_overs.add(str(fow["over"]))
    for row in evidence["progression"].get("overByOver") or []:
        valid_overs.add(str(row["over"]))
        valid_overs.add(f"{row['over']}.0")

    valid_nums: set[str] = set()
    _collect_numbers(evidence, valid_nums)
    lowered_allowed = {n.lower() for n in allowed_names}

    for text_line in all_texts:
        cleaned = text_line.strip()
        if len(cleaned) < 10 or len(cleaned) > 400:
            return False, "invalid_length"
        if any((ord(c) < 32 and c not in ("\n", "\t")) or ord(c) == 127 for c in cleaned):
            return False, "control_chars"
        if _SECRET_LEAK_RE.search(cleaned):
            return False, "secret_or_prompt_leak"

        for m in _SCORE_RE.finditer(cleaned):
            pair = (int(m.group(1)), int(m.group(2)))
            if pair not in valid_scores:
                return False, f"invalid_score:{pair[0]}/{pair[1]}"

        for m in _TARGET_RE.finditer(cleaned):
            if int(m.group(1)) not in valid_targets:
                return False, f"invalid_target:{m.group(1)}"

        for m in _OVER_RE.finditer(cleaned):
            val = m.group(0)
            if val in valid_overs:
                continue
            prefix = cleaned[max(0, m.start() - 25) : m.start()].lower()
            suffix = cleaned[m.end() : m.end() + 12].lower()
            is_rate = any(k in prefix for k in ("rate", "rrr", "rr", "economy", "econ", "sr"))
            is_rate = is_rate or suffix.startswith((" rpo", " per over"))
            if is_rate and val in valid_nums:
                continue
            return False, f"invalid_over:{val}"

        for m in _STAT_NUM_RE.finditer(cleaned):
            if m.group(1) not in valid_nums:
                return False, f"unsupported_stat:{m.group(1)}"

        for m in _CAP_PAIR_RE.finditer(cleaned):
            pair = m.group(1).lower()
            if pair not in lowered_allowed and pair not in _SAFE_CAP_PAIRS:
                return False, f"unknown_player_or_name:{m.group(1)}"

    return True, None


def serialize_summary_prompt(evidence: dict[str, Any]) -> str:
    return json.dumps(evidence, ensure_ascii=False)
