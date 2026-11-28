"""Version frontend URLs at image build time, including nested CSS imports."""

import hashlib
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ATTRIBUTES = re.compile(r"(?P<start>\b(?:href|src)\s*=\s*)(?P<quote>['\"])(?P<url>.*?)(?P=quote)")
IMPORTS = re.compile(
    r"(?P<start>@import\s+url\(\s*)(?P<quote>['\"])(?P<url>.*?)(?P=quote)(?P<end>\s*\))"
)
EXTENSIONS = {".css", ".js", ".svg"}


def asset_url(url, version):
    parts = urlsplit(url)
    if parts.scheme or parts.netloc or Path(parts.path).suffix not in EXTENSIONS:
        return url
    query = [
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key != "v"
    ]
    if version:
        query.append(("v", version))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def rewrite(source, version):
    def replace(match):
        quote = match["quote"]
        return (
            match["start"]
            + quote
            + asset_url(match["url"], version)
            + quote
            + (match.groupdict().get("end") or "")
        )

    return IMPORTS.sub(replace, ATTRIBUTES.sub(replace, source))


def version_assets(root):
    root = Path(root)
    sources = {
        path: rewrite(path.read_text(encoding="utf-8"), None)
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.suffix in EXTENSIONS | {".html"}
    }
    digest = hashlib.sha256()
    for path, source in sources.items():
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(source.encode() + b"\0")
    version = digest.hexdigest()[:16]
    for path, source in sources.items():
        path.write_text(rewrite(source, version), encoding="utf-8")
    return version


if __name__ == "__main__":
    print("Frontend asset version:", version_assets(Path(__file__).resolve().parents[3] / "web"))
