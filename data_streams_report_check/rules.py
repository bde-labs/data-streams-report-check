from typing import Optional

MAX_BYTES = 1000000
MAX_TIMESTAMP = 4294967295
INT192_MIN = -(2 ** 191)
INT192_MAX = 2 ** 191 - 1
MAX_BIG_CHARS = 60
HEX = "0123456789abcdefABCDEF"
DIGITS = "0123456789"
V3_PREFIX = "0003"


def is_feed_id(text: object) -> bool:
    return isinstance(text, str) and len(text) == 66 and text.startswith("0x") and all(ch in HEX for ch in text[2:])


def is_timestamp(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_TIMESTAMP


def parse_big(value: object) -> Optional[int]:
    """Read an integer written as a string (digits, optional leading minus) inside the signed 192-bit range."""
    if not isinstance(value, str) or not 0 < len(value) <= MAX_BIG_CHARS:
        return None
    digits = value[1:] if value.startswith("-") else value
    if digits == "" or any(ch not in DIGITS for ch in digits):
        return None
    number = int(value)
    if number < INT192_MIN or number > INT192_MAX:
        return None
    return number


def feed_key(feed_id: str) -> str:
    return feed_id.lower()


def feed_version_ok(feed_id: str) -> bool:
    """A v3 report data starts with its feed id, whose first two bytes are 0x0003."""
    return feed_key(feed_id)[2:6] == V3_PREFIX
