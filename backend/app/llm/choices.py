"""A model choice: a model and its effort, picked as one ("Claude Sonnet 5.5 · Medium").

Every model picker (Research, Skills, Team, Default models) offers model + effort combinations:
- each model offers a curated list of its effort levels (Tools → Models → "Effort levels to offer",
  config "efforts"), a subset of the levels its vendor accepts (supported_efforts);
- a model with no effort setting is a single choice;
- a default (low/mid/high) is a single choice too: it carries its own model and effort, set in Settings,
  so changing a default changes the model and effort of everything set to it;
- the Lead (and a session's Lead) can also pick Auto: Low, Medium or High per question.

A choice is stored as (model tool id, effort). Effort None means the model's default level (config
"effort"), or for a default, the default's own effort.
"""
from typing import Any

from app.llm.effort import AUTO, EFFORTS

# Levels offered when a model's config has no "efforts" list yet, by model family.
CURATED = (
    ("claude-opus", ("medium", "high", "max")),
    ("claude-fable", ("high", "xhigh")),
    ("claude-mythos", ("high", "xhigh")),
    ("claude-sonnet", ("low", "medium", "high")),
    ("claude-haiku", ("low", "medium")),
)


def supported_efforts(cfg: dict[str, Any]) -> list[str]:
    """Levels the model's vendor accepts: Claude per model; OpenAI and Gemini low/medium/high; others none."""
    from app.llm.claude_features import supported_efforts as claude_levels
    from app.llm.providers import provider_of

    try:
        p = provider_of(cfg)
    except ValueError:
        return []
    if p.api == "anthropic":
        return list(claude_levels(cfg.get("model_id", "")))
    if p.reasoning_effort:
        return ["low", "medium", "high"]
    return []


def _ordered(levels: Any) -> list[str]:
    return [lv for lv in EFFORTS if lv in set(levels or [])]


def offered_efforts(cfg: dict[str, Any]) -> list[str]:
    """The curated levels a model offers in pickers (its "efforts" setting, else a starting list)."""
    supported = supported_efforts(cfg)
    if "efforts" in cfg and isinstance(cfg["efforts"], list):
        return [lv for lv in _ordered(cfg["efforts"]) if lv in supported]
    model_id = cfg.get("model_id", "")
    for prefix, levels in CURATED:
        if model_id.startswith(prefix):
            return [lv for lv in levels if lv in supported]
    return supported


def default_level(cfg: dict[str, Any]) -> str | None:
    """The level used when a choice names the model without one (config "effort"), if the model takes it."""
    lv = cfg.get("effort")
    return lv if lv in supported_efforts(cfg) else None


def fit(cfg: dict[str, Any], level: str | None) -> str | None:
    """A level the model accepts: the level itself, else the nearest one it supports (None: no effort)."""
    supported = supported_efforts(cfg)
    if not level or not supported:
        return None
    if level in supported:
        return level
    i = EFFORTS.index(level) if level in EFFORTS else 2
    return min(supported, key=lambda s: (abs(EFFORTS.index(s) - i), -EFFORTS.index(s)))


def check(cfg: dict[str, Any], level: str | None, is_default: bool, allow_auto: bool) -> str | None:
    """Why a choice is invalid, or None. A default's level comes from Settings, so it takes none (or Auto)."""
    if level is None:
        return None
    if level == AUTO:
        return None if allow_auto else "Auto effort is for the Lead Analyst only."
    if level not in EFFORTS:
        return f"Effort must be one of {', '.join(EFFORTS)}, not {level!r}."
    if is_default:
        return "A default model carries its own effort (set in Settings → Default models)."
    if level not in supported_efforts(cfg):
        supported = supported_efforts(cfg)
        return ("This model takes no effort setting." if not supported
                else f"This model takes {', '.join(supported)}, not {level}.")
    return None


def final_level(cfg: dict[str, Any], planning: str | None, final: str | None) -> str | None:
    """The level the Lead's final analysis is raised to: the final setting fitted to the model, if it's
    above the planning level (with Auto, the level Auto picked). None: no raise."""
    target = fit(cfg, final)
    if not target:
        return None
    base = planning if planning in EFFORTS else None
    return target if base is None or EFFORTS.index(target) > EFFORTS.index(base) else None


def check_final(cfg: dict[str, Any], final: str | None) -> str | None:
    """Why a final-analysis level is invalid for this model, or None."""
    if final is None:
        return None
    if final == AUTO:
        return "The final analysis takes a level, not Auto."
    if final not in EFFORTS:
        return f"Effort must be one of {', '.join(EFFORTS)}, not {final!r}."
    supported = supported_efforts(cfg)
    if final not in supported:
        return ("This model takes no effort setting, so the final analysis can't be raised." if not supported
                else f"This model takes {', '.join(supported)}, not {final}.")
    return None
