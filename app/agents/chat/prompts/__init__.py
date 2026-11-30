from pathlib import Path

from app.utils import load_prompt_catalog

PROMPT_DIRECTORY = Path(__file__).parent
TOOL_DESCRIPTIONS = load_prompt_catalog(PROMPT_DIRECTORY / "tool_descriptions.json")


def load_chat_prompt(name, **context):
    prompt = (PROMPT_DIRECTORY / f"{name}.md").read_text(encoding="utf-8-sig").strip()
    if not prompt:
        raise ValueError(f"Empty chat prompt: {name}")
    for key, value in context.items():
        prompt = prompt.replace("{" + key + "}", str(value))
    return prompt
