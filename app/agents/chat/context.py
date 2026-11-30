"""Keep historical answers intact while sending shared source records only once."""
import json

from app.services.json_payload import compact_json
from app.services.tool_llm import ToolMessage


def history_messages(history):
    messages, sources = [], {}
    for role, content in history:
        if role == "assistant":
            try:
                previous = json.loads(content)
            except (ValueError, TypeError):
                previous = None
            if isinstance(previous, dict) and isinstance(previous.get("sources"), list):
                references, unidentified = [], []
                for source in previous.pop("sources"):
                    key = compact_json(source)
                    if key not in sources:
                        sources[key] = source
                    if isinstance(source, dict) and isinstance(source.get("id"), str):
                        references.append(source["id"])
                    else:
                        unidentified.append(source)
                previous["source_catalog_ids"] = references
                if unidentified:
                    previous["unidentified_sources"] = unidentified
                content = compact_json(previous)
        messages.append(ToolMessage(role=role, content=content))
    if sources:
        messages.append(ToolMessage(role="user", content=compact_json({"historical_source_catalog": list(sources.values())})))
    return messages
