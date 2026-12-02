import re
from urllib.parse import urlsplit
from pathlib import Path

from app.graph.normalize import account, phone
from app.utils import render_prompt
from .receivers import ALIASES, BANKS, plain, qualified_indicators, receiver_mentions, unresolved_receivers


def bank_code(value):
    return ALIASES.get(plain(value or ""), (value or "").upper())


def canonical_indicator(indicator) -> str:
    raw = indicator.raw.strip()
    if indicator.kind in {"bank_account", "wallet", "phone"}:
        candidates = re.findall(r"(?<!\w)\+?[0-9oO](?:[0-9oO\s.\-]*[0-9oO])?(?!\w)", raw)
        candidates = [value for value in candidates if re.search(r"\d", value)
                      and 6 <= len(re.sub(r"[^0-9oO]", "", value)) <= 20]
        if len(candidates) != 1:
            raise ValueError("Indicator must contain exactly one numeric identifier")
        raw = candidates[0].replace("o", "0").replace("O", "0")
        if indicator.kind == "bank_account":
            return account("bank", bank_code(indicator.bank), raw)
        if indicator.kind == "wallet":
            return account("momo_wallet", "MoMo", raw)
        return "phone:" + phone(raw)
    parsed = urlsplit(raw if "://" in raw else "https://" + raw)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if not host or "." not in host or parsed.username or parsed.password:
        raise ValueError("Invalid URL indicator")
    if host in {"bit.ly", "tinyurl.com", "t.co"}:
        return "url:" + host + parsed.path
    return "domain:" + host


def _mentioned_numbers(mentions, text, raw):
    # The raw quote may contain a bank label; a substring of a longer number
    # must never be accepted as a separate account.
    spans = [match.span() for match in re.finditer(re.escape(raw), text, re.I)]
    return [m for m in mentions if any(start <= m.start and m.end <= end for start, end in spans)]


def _explicit_other_bank(bank, text, mention):
    if not bank or bank_code(bank) in BANKS:
        return False
    name = plain(bank)
    if (not re.fullmatch(r"[a-z][a-z0-9 ]{1,29}", name)
            or re.search(r"\b(?:khong|chua|ro|biet|unknown|null|none|unspecified|n a|na|khac)\b", name)):
        return False
    qualifier = r"\b(?:ngan hang|bank)\s+" + re.escape(name)
    before = plain(text[max(0, mention.start - 100):mention.start])
    after = plain(text[mention.end:mention.end + 100])
    return bool(re.search(qualifier + r"\s*[:\-]?$", before) or re.match(r"^[(,:\-]?\s*" + qualifier + r"\b", after))


def _is_personal_phone(raw):
    digits = re.sub(r"\D", "", raw.replace("o", "0").replace("O", "0"))
    return bool(re.fullmatch(r"(?:0|84)[0-9]{9}", digits))


def validate_report(result, text):
    mentions = receiver_mentions(text)
    # Chỉ từ chối khi model BỊA số (không phải số nhận tiền nào trong tin, vd lấy mã OTP). Lệch loại/đoạn chữ thì bỏ qua:
    # cuối hàm danh sách này luôn được tính lại từ chính văn bản. Trước đây bắt khớp y hệt làm 7/7 ca AIOutputError
    # (đều là tin có số thiếu tên ngân hàng) dù kết quả của model bị ghi đè.
    # Số nhận tiền có thật trong tin (kể cả đã ghi rõ ngân hàng); mã OTP, số dư, hợp đồng… không thuộc đây
    lead_numbers = {m.number for m in mentions if m.kind in {"bank_account", "wallet", "receiver"}}
    if any(item.number not in lead_numbers for item in getattr(result, "unresolved_receivers", ())):
        raise ValueError("Số nhận tiền chưa xác minh phải là đoạn số có trong tin báo.")
    scoped = []
    qualified_other_mentions = set()
    for index, indicator in enumerate(result.indicators):
        if indicator.raw.casefold() not in text.casefold():
            raise ValueError(render_prompt(Path(__file__).parent / "prompts" / "indicator_raw.md", index=index))
        if indicator.kind in {"bank_account", "wallet", "phone"}:
            matched = _mentioned_numbers(mentions, text, indicator.raw)
            if indicator.kind == "phone" and not _is_personal_phone(indicator.raw):
                continue   # tổng đài 1900/1800, số ngắn: không phải số nhận tiền → bỏ chỉ báo, không hỏng cả lượt
            if not matched:
                raise ValueError(render_prompt(Path(__file__).parent / "prompts" / "indicator_type.md", index=index))
            # No bank/provider identity can be assigned to an explicitly
            # unqualified receiver, even when it looks like a phone number.
            other_bank_matches = {m for m in matched if indicator.kind == "bank_account"
                                  and _explicit_other_bank(indicator.bank, text, m)}
            if all(m.unresolved() for m in matched) and not other_bank_matches:
                continue
            named = {m.provider for m in matched if m.provider}
            if indicator.kind == "bank_account" and not (indicator.bank or "").strip() and len(named) == 1:
                # Model để trống ngân hàng nhưng văn bản ghi rõ cạnh số → lấy theo văn bản (không phải mâu thuẫn).
                # Ghi SAI ngân hàng (vd TCB thành ACB) vẫn bị từ chối bên dưới.
                indicator.bank = named.pop()
            if indicator.kind == "bank_account" and not any(
                m.provider == bank_code(indicator.bank) or m in other_bank_matches
                for m in matched
            ):
                raise ValueError(render_prompt(Path(__file__).parent / "prompts" / "indicator_bank.md", index=index))
            if indicator.kind == "wallet" and not any(m.provider == "MOMO" for m in matched):
                raise ValueError(render_prompt(Path(__file__).parent / "prompts" / "indicator_type.md", index=index))
            qualified_other_mentions.update(other_bank_matches)
        try:
            canonical_indicator(indicator)
        except ValueError:
            raise ValueError(render_prompt(Path(__file__).parent / "prompts" / "indicator_type.md", index=index)) from None
        scoped.append(indicator)
    keys = {canonical_indicator(item) for item in scoped}
    for item in qualified_indicators(mentions):
        key = canonical_indicator(item)
        if key not in keys and len(scoped) < 30:
            scoped.append(item)
            keys.add(key)
    result.indicators = scoped
    result.unresolved_receivers = unresolved_receivers(m for m in mentions if m not in qualified_other_mentions)


def redact_text(text: str) -> str:
    def replace(match):
        digits = "".join(character for character in match.group() if character.isdigit())
        return digits[:2] + "****" + digits[-2:]
    return re.sub(r"(?<!\w)(?:\+?\d[\s.\-]*){7,}(?!\w)", replace, text)
