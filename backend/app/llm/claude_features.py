"""Which Claude models support the mid-conversation features this app uses.

- System messages in `messages` ({"role": "system", ...} after the history): per-turn instructions
  (the date, a skill's note) go there instead of the top-level system prompt, so the cached
  conversation prefix isn't invalidated. Other models get the same text folded into the user's
  message.
- Per-message effort ({"role": "system", "content": [], "output_config": {"effort": ...}}, beta):
  changes effort between questions without invalidating the cached conversation, which a change of
  the top-level effort would. Other models change the top-level effort instead.
Model ids are compared without a context suffix such as "[1m]".
"""
SYSTEM_MESSAGES = {
    "claude-opus-5-5", "claude-opus-5", "claude-opus-4-8", "claude-sonnet-5-5", "claude-haiku-5-5",
    "claude-fable-5", "claude-fable-5-1", "claude-fable-5-2", "claude-mythos-5", "claude-mythos-5-1", "claude-mythos-5-2",
}
MESSAGE_EFFORT = SYSTEM_MESSAGES - {"claude-opus-4-8", "claude-fable-5", "claude-mythos-5"}
MESSAGE_EFFORT_BETA = "mid-conversation-output-config-2026-07-01"
# Effort Claude uses when none is sent (medium on Opus 5.5 and Haiku 5.5, high on the others).
MEDIUM_DEFAULT = {"claude-opus-5-5", "claude-haiku-5-5"}


def _base(model_id: str) -> str:
    return model_id.split("[", 1)[0].strip()


def supports_system_messages(model_id: str) -> bool:
    return _base(model_id) in SYSTEM_MESSAGES


def supports_message_effort(model_id: str) -> bool:
    return _base(model_id) in MESSAGE_EFFORT


def default_effort(model_id: str) -> str:
    return "medium" if _base(model_id) in MEDIUM_DEFAULT else "high"
