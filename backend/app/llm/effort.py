"""Effort: how hard a model works on each answer (thinking depth, thoroughness, token spend).

Set in three places, most specific first:
  1. a skill, for its own run;
  2. a team member (Lead or specialist), for every run of that member;
  3. the model, in its config ("effort"), for everything that uses it.
None at every level sends no effort, and the vendor's own default applies (for Claude: medium on
Opus 5.5 and Haiku 5.5, high on Sonnet 5.5).

Claude takes the level as is. OpenAI-compatible vendors that support a reasoning effort (OpenAI,
Gemini) get the nearest level they accept; the others ignore it.
"""
import re
from typing import Any

EFFORTS = ("low", "medium", "high", "xhigh", "max")
LABELS = {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high", "max": "Max"}
# The Lead only: Low, Medium or High chosen per question from how much it asks (see auto_effort).
AUTO = "auto"
# OpenAI-style reasoning_effort accepts low / medium / high.
OPENAI_EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}


class InvalidEffort(ValueError):
    pass


def normalize(value: Any, allow_auto: bool = False) -> str | None:
    """A valid effort level, or None for "not set". Raises InvalidEffort for anything else."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    v = str(value).strip().lower()
    if v == AUTO:
        if allow_auto:
            return v
        raise InvalidEffort("Auto effort is for the Lead Analyst only.")
    if v not in EFFORTS:
        raise InvalidEffort(f"Effort must be one of {', '.join(EFFORTS)} (or empty for the default), not {value!r}.")
    return v


def pick(*levels: str | None) -> str | None:
    """The first level that is set (most specific first)."""
    return next((lv for lv in levels if lv), None)


# Asks for depth: a full or multi-step analysis, a trade design, a comparison of scenarios.
DEEP = re.compile(r"\b(full|deep|in-depth|thorough|detailed|thesis|valuation|dcf|strateg(?:y|ies)|trades?|spreads?|"
                  r"condors?|straddles?|strangles?|scenarios?|risk assessment|earnings preview|recommend\w*|"
                  r"build|design|evaluate|rank)\b", re.I)


def auto_effort(question: str, attachments: int = 0, follow_up: bool = False) -> tuple[str, str]:
    """(level, why) for a question when the Lead's effort is Auto: High for a broad or multi-step
    question, Medium otherwise, and Low for a short follow-up that names no ticker (a session's first
    question is at least Medium). Instant and free: it reads the question, it doesn't ask a model."""
    from app.estimate import BROAD, NOT_TICKERS

    text = question.replace("*", "")
    words = len(text.split())
    tickers = {w.lstrip("$") for w in re.findall(r"\$?\b[A-Z]{1,5}\b", text)} - NOT_TICKERS
    signals: list[tuple[int, str]] = []
    if words > 60:
        signals.append((2, f"long question ({words} words)"))
    elif words > 20:
        signals.append((1, f"{words} words"))
    if len(tickers) >= 2:
        signals.append((2 if len(tickers) >= 4 else 1, f"{len(tickers)} tickers"))
    if BROAD.search(text):
        signals.append((1, "comparison or screen"))
    if DEEP.search(text):
        signals.append((1, "asks for depth"))
    if attachments:
        signals.append((1, "attached documents"))
    score = sum(n for n, _ in signals)
    why = ", ".join(w for _, w in signals)
    if score >= 3:
        return "high", why
    if score == 0 and follow_up and not tickers:  # naming a ticker can start a new topic
        return "low", "short follow-up, no new ticker"
    return "medium", why or "a first question"
