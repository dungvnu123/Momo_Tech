from pathlib import Path

from app.agents.base import BaseAgent
from app.utils import render_prompt


class DefaultAgent(BaseAgent):
    agent_id = "default"
    name = "Default Agent"
    prompt_file = Path(__file__).with_name("prompt.md")
    fallback_system_prompt = render_prompt(Path(__file__).with_name("fallback_prompt.md"))
