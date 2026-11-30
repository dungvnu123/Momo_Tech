"""Compact model JSON without changing source strings or numeric literals."""

import json


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def compact_json_text(value):
    try:
        json.loads(value)
    except (ValueError, TypeError):
        return value
    result, in_string, escaped = [], False, False
    for character in value:
        if in_string:
            result.append(character)
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
            result.append(character)
        elif character not in " \t\r\n":
            result.append(character)
    return "".join(result)
