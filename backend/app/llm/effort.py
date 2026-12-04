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
from typing import Any

EFFORTS = ("low", "medium", "high", "xhigh", "max")
LABELS = {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high", "max": "Max"}
# OpenAI-style reasoning_effort accepts low / medium / high.
OPENAI_EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}


class InvalidEffort(ValueError):
    pass


def normalize(value: Any) -> str | None:
    """A valid effort level, or None for "not set". Raises InvalidEffort for anything else."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    v = str(value).strip().lower()
    if v not in EFFORTS:
        raise InvalidEffort(f"Effort must be one of {', '.join(EFFORTS)} (or empty for the default), not {value!r}.")
    return v


def pick(*levels: str | None) -> str | None:
    """The first level that is set (most specific first)."""
    return next((lv for lv in levels if lv), None)
