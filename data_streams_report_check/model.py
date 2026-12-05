import json
from typing import Any, Dict, List, Optional, Tuple

from .rules import MAX_BYTES, MAX_TIMESTAMP, DIGITS, feed_key, is_feed_id, is_timestamp, parse_big

Finding = Tuple[int, str, str, str]
Report = Dict[str, Any]
Policy = Dict[str, Any]
TIME_FIELDS = ("valid_from", "observations", "expires_at")
PRICE_FIELDS = ("price", "bid", "ask")


class InputError(Exception):
    pass


class JsonProblem(Exception):
    pass


def no_constant(name: str) -> Any:
    raise JsonProblem("the JSON constant %s is not allowed" % name)


def no_float(text: str) -> Any:
    raise JsonProblem("a number with a fraction or exponent is not allowed")


def no_duplicates(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise JsonProblem("a key is repeated in one object")
        out[key] = value
    return out


def loads(text: str) -> Any:
    try:
        return json.loads(text, parse_float=no_float, parse_constant=no_constant, object_pairs_hook=no_duplicates)
    except JsonProblem:
        raise
    except (ValueError, RecursionError):
        raise JsonProblem("the text is not valid JSON")


def decode(data: bytes, what: str) -> str:
    if len(data) > MAX_BYTES:
        raise InputError("the %s file is larger than 1,000,000 bytes" % what)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("the %s file is not UTF-8" % what)


def parse_feed_list(policy: Dict[str, Any], key: str) -> List[str]:
    value = policy[key]
    if not isinstance(value, list) or not all(is_feed_id(item) for item in value):
        raise InputError("%s must be a list of feed ids (0x and 64 hex digits)" % key)
    return [feed_key(item) for item in value]


def parse_policy(data: bytes) -> Policy:
    """Read the policy file, or raise InputError."""
    text = decode(data, "policy")
    try:
        raw = loads(text)
    except JsonProblem as exc:
        raise InputError("%s" % exc)
    if not isinstance(raw, dict):
        raise InputError("the root must be a JSON object")
    for key in raw:
        if key not in ("expected_feed_ids", "max_report_age_s", "dex_state_feed_ids"):
            raise InputError("a key is not one of the three known keys")
    for key in ("expected_feed_ids", "max_report_age_s"):
        if key not in raw:
            raise InputError("the key %s is missing" % key)
    policy: Policy = {"expected_feed_ids": parse_feed_list(raw, "expected_feed_ids"), "dex_state_feed_ids": []}
    if "dex_state_feed_ids" in raw:
        policy["dex_state_feed_ids"] = parse_feed_list(raw, "dex_state_feed_ids")
    if not is_timestamp(raw["max_report_age_s"]):
        raise InputError("max_report_age_s must be an integer from 0 to %d" % MAX_TIMESTAMP)
    policy["max_report_age_s"] = raw["max_report_age_s"]
    return policy


def parse_now(text: str) -> int:
    if text == "" or any(ch not in DIGITS for ch in text):
        raise InputError("--now must be whole seconds from 0 to %d written in digits only" % MAX_TIMESTAMP)
    trimmed = text.lstrip("0") or "0"
    if len(trimmed) > len(str(MAX_TIMESTAMP)):
        raise InputError("--now must be whole seconds from 0 to %d written in digits only" % MAX_TIMESTAMP)
    value = int(trimmed)
    if value > MAX_TIMESTAMP:
        raise InputError("--now must be whole seconds from 0 to %d written in digits only" % MAX_TIMESTAMP)
    return value


def split_lines(data: bytes) -> List[str]:
    text = decode(data, "reports")
    if text == "":
        raise InputError("the reports file is empty")
    lines = text.split(chr(10))
    if lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith(chr(13)) else line for line in lines]


def parse_report(number: int, text: str) -> Tuple[Optional[Report], List[Finding]]:
    """Return the report, or None and the shape findings for this line."""
    def bad(message: str) -> Tuple[None, List[Finding]]:
        return None, [(number, "shape", "error", message)]

    if text == "":
        return bad("the line is empty")
    try:
        raw = loads(text)
    except JsonProblem as exc:
        return bad(str(exc))
    if not isinstance(raw, dict):
        return bad("the line must be a JSON object")
    problems: List[Finding] = []
    report: Report = {}
    if "feed_id" not in raw:
        problems.append((number, "shape", "error", "the field feed_id is missing"))
    elif not is_feed_id(raw["feed_id"]):
        problems.append((number, "shape", "error", "feed_id must be 0x and 64 hex digits"))
    else:
        report["feed_id"] = raw["feed_id"]
    for name in TIME_FIELDS:
        if name not in raw:
            problems.append((number, "shape", "error", "the field %s is missing" % name))
        elif not is_timestamp(raw[name]):
            problems.append((number, "shape", "error", "%s must be an integer from 0 to %d" % (name, MAX_TIMESTAMP)))
        else:
            report[name] = raw[name]
    for name in PRICE_FIELDS:
        if name not in raw:
            problems.append((number, "shape", "error", "the field %s is missing" % name))
        elif parse_big(raw[name]) is None:
            problems.append((number, "shape", "error", "%s must be a string of digits, with an optional leading minus, inside the signed 192-bit range" % name))
        else:
            report[name] = parse_big(raw[name])
    if not problems and report["valid_from"] > report["observations"]:
        problems.append((number, "shape", "error", "valid_from is greater than observations"))
    if problems:
        return None, problems
    return report, []
