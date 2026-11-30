from pathlib import Path
from app.utils import load_prompt_catalog

_TEXT = load_prompt_catalog(Path(__file__).parent / 'prompts/validation.json')

def _same_ids(actual, expected):
    if len(actual) != len(set(actual)) or set(actual) != set(expected):
        raise ValueError(_TEXT['same_ids'])
