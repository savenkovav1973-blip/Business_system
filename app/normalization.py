import re
from collections.abc import Iterable

_PHONE_NON_DIGITS = re.compile(r"\D")
_EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def normalize_phone(value: object) -> str | None:
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return None
    digits = _PHONE_NON_DIGITS.sub("", str(value))
    if len(digits) == 10:
        digits = "7" + digits
    elif len(digits) == 11 and digits[0] == "8":
        digits = "7" + digits[1:]
    elif len(digits) != 11 or digits[0] != "7":
        return None
    return "+" + digits


def normalize_email(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    return cleaned if _EMAIL_PATTERN.fullmatch(cleaned) else None


def normalize_contacts(values: Iterable[object], normalizer) -> set[str]:
    normalized = (normalizer(value) for value in values)
    return {value for value in normalized if value is not None}
