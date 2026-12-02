import re
import unicodedata
from .constants import ACC_RE,URL_RE,OFFICIAL_DOMAIN,OFFICIAL_PAY_PAGE
def plain(s: str) -> str:
    s = s.replace('đ', 'd').replace('Đ', 'D')
    return ''.join((c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn'))

def norm_number(raw: str) -> str:
    return re.sub('[ .]', '', raw).replace('o', '0').replace('O', '0')

def extract_indicators(text: str) -> dict:
    nums = [norm_number(m) for m in ACC_RE.findall(text)]
    nums = [n for n in nums if n.isdigit() and 8 <= len(n) <= 16]
    phones = [n for n in nums if len(n) == 10 and n[0] == '0']
    return {'accounts': [n for n in nums if n not in phones], 'phones': phones,
            'urls': [u for u in URL_RE.findall(text) if not is_official(u)]}


def host(url: str) -> str:
    return url.lower().split('/')[0]


def is_official(url: str) -> bool:
    h = host(url)
    return h == OFFICIAL_DOMAIN or h.endswith('.' + OFFICIAL_DOMAIN)


def official_pay_link(text: str) -> bool:
    """Tin có dẫn tới đúng trang thu tiền chính thức."""
    return any(host(u) == OFFICIAL_PAY_PAGE for u in URL_RE.findall(text))
