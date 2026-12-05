import sys
from typing import List

from .checks import NOTE, evaluate
from .model import InputError, parse_now, parse_policy, split_lines
from .rules import MAX_BYTES

USAGE = "error: expected --reports FILE --policy FILE --now SECONDS"
FLAGS = ("--reports", "--policy", "--now")


def read(path: str) -> bytes:
    try:
        with open(path, "rb") as fh:
            data: bytes = fh.read(MAX_BYTES + 1)
    except OSError:
        raise InputError("cannot read file")
    return data


def parse_args(argv: List[str]) -> List[str]:
    if len(argv) != 6:
        return []
    values = {}
    for i in (0, 2, 4):
        if argv[i] not in FLAGS or argv[i] in values or argv[i + 1] == "":
            return []
        values[argv[i]] = argv[i + 1]
    return [values[f] for f in FLAGS]


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    if not args:
        sys.stderr.write(USAGE + chr(10))
        return 2
    reports_path, policy_path, now_text = args
    try:
        now = parse_now(now_text)
        try:
            policy = parse_policy(read(policy_path))
        except InputError as exc:
            raise InputError("%s: %s" % (policy_path, exc))
        try:
            lines = split_lines(read(reports_path))
        except InputError as exc:
            raise InputError("%s: %s" % (reports_path, exc))
    except InputError as exc:
        sys.stderr.write("error: %s" % exc + chr(10))
        return 2
    found = evaluate(lines, policy, now)
    out = ["line %d: %s: %s" % (number, rule, text) for number, rule, _, text in found]
    count = {s: sum(1 for f in found if f[2] == s) for s in ("error", "warn", "info")}
    out.append("reports: %d, errors: %d, warnings: %d, info: %d" % (len(lines), count["error"], count["warn"], count["info"]))
    out.append(NOTE)
    sys.stdout.write("".join(x + chr(10) for x in out))
    return 1 if count["error"] > 0 else 0


def main_cli() -> int:
    return main(sys.argv[1:])
