"""Local prompt resources; schema structure and evidence logic stay in Python."""
from pathlib import Path

from app.utils import load_prompt_catalog

PROMPTS = Path(__file__).with_name("prompts")
MESSAGES = load_prompt_catalog(PROMPTS / "messages.json")
