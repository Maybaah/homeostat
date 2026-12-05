import os

PROVIDERS = ("auto", "claude", "gemini", "local")
ORDER = {"auto": ["claude", "gemini"], "claude": ["claude"], "gemini": ["gemini"], "local": []}


def provider() -> str:
    v = os.environ.get("HOMEOSTAT_LLM", "auto").strip().lower()
    return v if v in PROVIDERS else "auto"


def remote_order(want: str | None = None) -> list[str]:
    """LLM providers to try before the local fallback: claude-cli, then Gemini through the Worker."""
    return list(ORDER.get(want or provider(), ORDER["auto"]))
