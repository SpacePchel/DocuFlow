import re


def cents(text: str) -> int:
    compact = re.sub(r"[\s\u00a0\u202f]", "", text)
    if not re.fullmatch(r"\d{1,10}([,.]\d{1,2})?", compact):
        raise ValueError("Укажите сумму с точностью до копейки")
    whole, _, part = compact.replace(",", ".").partition(".")
    return int(whole) * 100 + int(part.ljust(2, "0"))
