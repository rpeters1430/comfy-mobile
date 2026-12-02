"""Roles a workflow author sets in ComfyUI by titling a node, so the phone follows the workflow instead of guessing.

A node titled exactly `📱 Prompt`, `📱 Negative` or `📱 Hide` (case and spacing ignored) takes that role.
Any other `📱 …` title only pins the node's settings to the top of the phone's list.
"""
MARK = "📱"
ROLES = {
    "prompt": "prompt", "positive prompt": "prompt", "your prompt": "prompt",
    "negative": "negative", "negative prompt": "negative",
    "hide": "hide", "hidden": "hide",
}
# How each role is written, for messages shown on the phone.
LABELS = {"prompt": f"{MARK} Prompt", "negative": f"{MARK} Negative", "hide": f"{MARK} Hide"}


def role(title) -> str | None:
    """'prompt', 'negative', 'hide' or None for a node title."""
    text = str(title or "").strip()
    if not text.startswith(MARK):
        return None
    return ROLES.get(" ".join(text[len(MARK):].split()).lower())
