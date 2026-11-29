from pathlib import Path

PROMPT_DIRECTORY = Path(__file__).parent


def load_chat_prompt(name, **context):
    prompt = (PROMPT_DIRECTORY / f"{name}.md").read_text(encoding="utf-8-sig").strip()
    if not prompt:
        raise ValueError(f"Empty chat prompt: {name}")
    for key, value in context.items():
        prompt = prompt.replace("{" + key + "}", str(value))
    return prompt
