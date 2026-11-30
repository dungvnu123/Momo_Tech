from pathlib import Path
import json
import re


def get_prompt_from_md(path: str | Path, default: str = "") -> str:
    prompt_path = Path(path)
    if prompt_path.is_dir():
        prompt_path /= "prompt.md"
    if not prompt_path.is_file():
        return default
    return prompt_path.read_text(encoding="utf-8-sig").strip() or default


def render_prompt(path: str | Path, **context) -> str:
    prompt_path = Path(path)
    prompt = prompt_path.read_text(encoding="utf-8-sig").strip()
    if not prompt:
        raise ValueError(f"Empty prompt: {prompt_path}")
    return re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}",
                  lambda match: str(context[match[1]]) if match[1] in context else match[0], prompt)


def load_prompt_catalog(path: str | Path) -> dict[str, str]:
    prompt_path = Path(path)
    catalog = json.loads(prompt_path.read_text(encoding="utf-8-sig"))
    if not isinstance(catalog, dict) or not all(
        isinstance(key, str) and isinstance(value, str) and value.strip()
        for key, value in catalog.items()
    ):
        raise ValueError(f"Invalid prompt catalog: {prompt_path}")
    return catalog
