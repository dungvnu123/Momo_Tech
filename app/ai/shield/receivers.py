"""Find literal receiver references and the bank or wallet named next to each one."""
import re
import unicodedata
from dataclasses import dataclass

from .schemas import Indicator, UnresolvedReceiver


BANKS = {
    "ACB": ("acb", "a chau"), "TCB": ("tcb", "techcombank"),
    "VCB": ("vcb", "vietcombank", "vietcom bank"), "MBB": ("mbb", "mb", "mbbank", "mb bank", "quan doi"),
    "VPB": ("vpb", "vpbank"), "BIDV": ("bidv",), "CTG": ("ctg", "vietinbank", "vietin bank", "vtb", "icb"),
    "TPB": ("tpb", "tpbank"), "STB": ("stb", "sacombank"), "VIB": ("vib",),
    # Bổ sung các ngân hàng lớn còn thiếu (model hay ghi đúng tên mà bảng không nhận → từng làm hỏng cả lượt AI)
    "AGR": ("agribank", "agr", "vbard"), "SHB": ("shb",), "HDB": ("hdbank", "hd bank", "hdb"),
    "OCB": ("ocb",), "MSB": ("msb",), "SEAB": ("seabank", "sea bank"), "EIB": ("eximbank", "eib"),
    "LPB": ("lpbank", "lienvietpostbank", "lpb"),
}
ALIASES = {alias: code for code, aliases in BANKS.items() for alias in aliases}
_BANK = "(?P<alias>" + "|".join(sorted(ALIASES, key=len, reverse=True)) + ")"
_ACCOUNT = r"(?:tai khoan|so tk|stk|tk|bank account|account number)"
_LABEL_END = r"(?:\s+(?:nhan tien|nhan|thu huong))?(?:\s+(?:so|la))?\s*[:#]?\s*$"
_ACCOUNT_END = re.compile(r"\b" + _ACCOUNT + _LABEL_END)
_BANK_BEFORE = re.compile(r"\b" + _BANK + r"(?:\s*[,:(-]?\s*" + _ACCOUNT + r")?" + _LABEL_END)
_BANK_AFTER = re.compile(r"^\s*(?:[,;]\s*(?=ngan hang|bank)|[(\-:]?\s*)(?:(?:ngan hang(?: nhan)?|tai|bank)\s*:?\s*)?" + _BANK + r"\b")
_WALLET_END = re.compile(r"\b(?:vi|wallet)" + _LABEL_END)
_NAMED_WALLET_END = re.compile(r"\bvi\s+(?:[a-z]+\s+){1,3}so\s*[:#]?\s*$")
_OTHER_WALLET = re.compile(r"\bvi\s+(?:zalopay|zalo pay|vnpay|vn pay|shopeepay|viettel money|dien tu)" + _LABEL_END)
_PHONE_END = re.compile(r"\b(?:hotline|sdt|so dien thoai|lien he|goi|call|phone)(?:\s+(?:so|toi))?\s*[:#]?\s*$")
_MOMO_END = re.compile(r"\bmomo" + _LABEL_END)
_MOMO_AFTER = re.compile(r"^\s*[(\-:]?\s*(?:vi\s+)?momo\b")
_NUMBER = re.compile(r"(?<![\w*])\+?[0-9oO](?:[ .\-]?[0-9oO]){5,}(?![\w*])")
_CURRENCY = re.compile(r"^(?:dong|vnd|d|trieu|nghin|ngan(?!\s+hang\b)|k)\b|^₫")
_DESTINATION = re.compile(
    r"\b(?:(?:chuyen(?: khoan| tien| coc)?|ck|gui (?:tien|coc)|nop tien)"
    r"(?:\s+\d[\d., ]*(?:dong|vnd|trieu|nghin|tr|k|d)(?: dong)?)?\s+(?:vao|toi|den|sang|cho)(?:\s+so)?"
    r"|(?:so|nguoi|ben) (?:thu huong|nhan)(?: tien)?)\s*[:#]?\s*$"
)
_NON_RECEIVER = re.compile(r"\b(?:otp|ma giao dich|hop dong|hotline|so du|ma xac (?:nhan|thuc))\b")


def plain(value):
    value = unicodedata.normalize("NFD", value.casefold().replace("đ", "d"))
    return " ".join("".join(char for char in value if not unicodedata.combining(char)).split())


@dataclass(frozen=True)
class Mention:
    start: int
    end: int
    raw: str
    number: str
    kind: str | None
    provider: str | None
    labeled: bool

    def unresolved(self):
        if self.kind in {"receiver", "bank_account", "wallet"} and not self.provider:
            return UnresolvedReceiver(kind=self.kind, raw=self.raw, number=self.number)
        return None


def receiver_mentions(text):
    mentions = []
    for match in _NUMBER.finditer(text):
        raw = match.group()
        number = re.sub(r"\D", "", raw.lower().replace("o", "0"))
        if not 6 <= len(number) <= 20 or not any(ch.isdigit() for ch in raw):
            continue
        before = plain(text[max(0, match.start() - 100):match.start()])
        after = plain(text[match.end():match.end() + 60])
        if _CURRENCY.match(after):
            continue
        preceding_bank = _BANK_BEFORE.search(before)
        bank = preceding_bank or _BANK_AFTER.match(after)
        momo = _MOMO_END.search(before) or _MOMO_AFTER.match(after)
        label_text = before[:preceding_bank.start()].strip() if preceding_bank else before
        labeled = bool(_ACCOUNT_END.search(before) or _ACCOUNT_END.search(label_text)
                       or _DESTINATION.search(label_text))
        kind = provider = None
        if momo:
            kind = "wallet"
            labeled = bool(re.search(r"\b(?:vi\s+momo|momo)\s*[:#]?$", before)
                           or _WALLET_END.search(before) or _DESTINATION.search(before))
            if re.fullmatch(r"(?:0|84)[0-9]{9}", number):
                provider = "MOMO"
        elif bank:
            kind = "bank_account"
            if not raw.startswith("+"):
                provider = ALIASES[bank["alias"]]
        elif _ACCOUNT_END.search(before):
            kind = "bank_account"
        elif _WALLET_END.search(before) or _OTHER_WALLET.search(before):
            kind = "wallet"
        elif wallet := _NAMED_WALLET_END.search(before):
            if not _NON_RECEIVER.search(wallet.group()):
                kind = "wallet"
        elif _DESTINATION.search(before):
            kind = "receiver"
        elif _PHONE_END.search(before):
            kind = "phone"
            labeled = True
        mentions.append(Mention(match.start(), match.end(), raw, number, kind, provider, labeled))
    return mentions


def unresolved_receivers(mentions):
    unique = {}
    for mention in mentions:
        candidate = mention.unresolved()
        if candidate:
            unique.setdefault((candidate.kind, candidate.number), candidate)
    return list(unique.values())


def qualified_indicators(mentions):
    """Emit only explicitly labeled contacts or receivers with local provider evidence."""
    for mention in mentions:
        if not mention.labeled:
            continue
        if mention.kind == "bank_account" and mention.provider:
            yield Indicator(kind="bank_account", raw=mention.raw, bank=mention.provider)
        elif mention.kind == "wallet" and mention.provider == "MOMO":
            yield Indicator(kind="wallet", raw=mention.raw)
        elif mention.kind == "phone" and re.fullmatch(r"(?:0|84)[0-9]{9}", mention.number):
            yield Indicator(kind="phone", raw=mention.raw)
