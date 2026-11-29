import ipaddress
import re
from urllib.parse import urlsplit


def safe_source_url(value):
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            return False
        host = parsed.hostname.lower()
        if "." not in host or host.endswith((".localhost", ".local", ".internal")):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return not host.rsplit(".", 1)[-1].isdigit()
    except ValueError:
        return False


def safe_search_query(query):
    # Search receives public brand/campaign/domain terms, not query strings or numeric identifiers.
    query = re.sub(r"https?://\S+", lambda match: urlsplit(match[0]).hostname or "", query)
    query = re.sub(r"[\w.+-]+@[\w.-]+", " ", query)
    query = re.sub(r"(?i)\b(?:otp|pin|password|mật khẩu|mã xác thực)\s*[:=]?\s*\S+", " ", query)
    query = re.sub(r"\b\d[\d .+-]{5,}\d\b", " ", query)
    query = re.sub(r"\b\d{5,}\b", " ", query)
    query = " ".join(query.split())[:300]
    if len(query) < 3:
        raise ValueError("No public search terms")
    return query
