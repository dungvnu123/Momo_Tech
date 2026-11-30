import re

_INSERT_OR = re.compile(
    "^\\s*INSERT\\s+OR\\s+(REPLACE|IGNORE)\\s+INTO\\s+([A-Za-z_][\\w.]*)\\s*(\\([^)]*\\))?\\s*",
    re.I,
)


def _placeholders(text: str) -> str:
    out, quoted = ([], False)
    for ch in text:
        if ch == "'":
            quoted = not quoted
            out.append(ch)
        elif ch == "%":
            out.append("%%")
        elif ch == "?" and (not quoted):
            out.append("%s")
        else:
            out.append(ch)
    return "".join(out)


def pg(query: str) -> str:
    return _placeholders(query)
