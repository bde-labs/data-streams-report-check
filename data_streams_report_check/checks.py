from typing import Dict, List

from .model import Finding, Policy, Report, parse_report
from .rules import feed_key, feed_version_ok

NOTE = "note: decision support on already-decoded fields; not an audit, no signature or ABI check, and no statement about any price"


def report_findings(number: int, report: Report, policy: Policy, now: int, last: Dict[str, int]) -> List[Finding]:
    out: List[Finding] = []
    key = feed_key(report["feed_id"])
    if report["valid_from"] > now:
        out.append((number, "not-yet-valid", "error", "valid_from is after now"))
    if report["observations"] > now:
        out.append((number, "future", "error", "observations is after now"))
    if report["observations"] + policy["max_report_age_s"] < now:
        out.append((number, "stale", "error", "observations plus max_report_age_s is before now"))
    if report["expires_at"] < now:
        out.append((number, "expired", "error", "expires_at is before now"))
    if key not in policy["expected_feed_ids"]:
        out.append((number, "unexpected-feed", "error", "the feed_id is not in expected_feed_ids"))
    if not feed_version_ok(key):
        out.append((number, "feed-version", "error", "the first two bytes of the feed_id are not 0x0003, so this is not a v3 report"))
    price, bid, ask = report["price"], report["bid"], report["ask"]
    if bid > price or price > ask:
        out.append((number, "price-range", "error", "bid, price and ask are not in order (bid <= price <= ask)"))
    if price <= 0:
        out.append((number, "non-positive-price", "warn", "warning: price is not above 0; this is an application choice, not a vendor rule"))
    if key in policy["dex_state_feed_ids"] and not (price == bid == ask):
        out.append((number, "dex-state", "error", "price, bid and ask must be equal for a dex_state feed"))
    if key in last:
        seen = last[key]
        if report["observations"] == seen:
            out.append((number, "replay", "error", "observations equals the previous accepted report for this feed"))
        elif report["observations"] < seen:
            out.append((number, "out-of-order", "error", "observations is older than the previous accepted report for this feed"))
        elif report["valid_from"] - seen != 1:
            out.append((number, "window-gap", "info", "info: valid_from is %d seconds after the previous accepted observations, not 1" % (report["valid_from"] - seen)))
    if not any(f[2] == "error" for f in out):
        last[key] = report["observations"]
    return out


def evaluate(lines: List[str], policy: Policy, now: int) -> List[Finding]:
    out: List[Finding] = []
    last: Dict[str, int] = {}
    for number, text in enumerate(lines, 1):
        report, problems = parse_report(number, text)
        if report is None:
            out.extend(problems)
        else:
            out.extend(report_findings(number, report, policy, now, last))
    return out
