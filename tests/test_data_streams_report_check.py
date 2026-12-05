import contextlib
import io
import json
import os
import unittest
from typing import Any, Dict, List, Optional, Tuple

from data_streams_report_check.checks import NOTE, evaluate
from data_streams_report_check.cli import main
from data_streams_report_check.model import InputError, parse_now, parse_policy, split_lines
from data_streams_report_check.rules import feed_version_ok, is_feed_id, is_timestamp, parse_big

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = 1700000000
FEED = "0x0003" + "a1" * 30
OTHER = "0x0003" + "b2" * 30
DEX = "0x0003" + "c3" * 30
V8 = "0x0008" + "d4" * 30
UNEXPECTED = "0x0003" + "e5" * 30
PRICE, BID, ASK = "2500000000000000000000", "2499000000000000000000", "2501000000000000000000"


def policy(**changes: Any) -> Dict[str, Any]:
    base: Dict[str, Any] = {"expected_feed_ids": [FEED, OTHER, DEX, V8], "max_report_age_s": 60, "dex_state_feed_ids": [DEX]}
    base.update(changes)
    return base


def report(**changes: Any) -> Dict[str, Any]:
    base: Dict[str, Any] = {"feed_id": FEED, "valid_from": 1699999950, "observations": 1699999950, "expires_at": 1700000500, "price": PRICE, "bid": BID, "ask": ASK}
    base.update(changes)
    return base


def check(reports: List[Dict[str, Any]], now: int = NOW, pol: Optional[Dict[str, Any]] = None) -> List[Tuple[int, str, str]]:
    parsed = parse_policy(json.dumps(pol if pol is not None else policy()).encode("utf-8"))
    return [(n, r, s) for n, r, s, _ in evaluate([json.dumps(x) for x in reports], parsed, now)]


def rules_for(**changes: Any) -> List[str]:
    return [r for _, r, _ in check([report(**changes)])]


def run(args: List[str]) -> List[object]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return [code, out.getvalue(), err.getvalue()]


def sample(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


def cli(reports: str, pol: str = "policy.json", now: str = "1700000000") -> List[object]:
    return run(["--reports", sample(reports), "--policy", sample(pol), "--now", now])


def input_error(call: Any, data: bytes) -> str:
    try:
        call(data)
    except InputError as exc:
        return str(exc)
    return ""


class ReportCheckTests(unittest.TestCase):
    def test_good_file_exits_zero(self) -> None:
        self.assertEqual(check([report()]), [])
        code, out, err = cli("good.jsonl")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "reports: 5, errors: 0, warnings: 0, info: 0" + chr(10) + NOTE + chr(10))
        self.assertIn("not an audit", NOTE)

    def test_shape_rules(self) -> None:
        self.assertEqual(rules_for(feed_id="0x12"), ["shape"])
        self.assertEqual(rules_for(feed_id="0x" + "g" * 64), ["shape"])
        self.assertEqual(rules_for(feed_id=5), ["shape"])
        for name in ("valid_from", "observations", "expires_at"):
            for bad in (-1, 4294967296, "5", True, None):
                with self.subTest(name=name, bad=bad):
                    self.assertEqual(rules_for(**{name: bad}), ["shape"])
        for name in ("price", "bid", "ask"):
            for bad in (5, "", "-", "1x", "1.5", " 5", "1" * 61, str(2 ** 191), str(-(2 ** 191) - 1)):
                with self.subTest(name=name, bad=bad):
                    self.assertEqual(rules_for(**{name: bad}), ["shape"])
        self.assertEqual(rules_for(price=str(2 ** 191 - 1), ask=str(2 ** 191 - 1)), [])
        self.assertEqual(rules_for(bid=str(-(2 ** 191)), price="0", ask="0"), ["non-positive-price"])
        self.assertEqual(rules_for(valid_from=1699999951, observations=1699999950), ["shape"])
        self.assertEqual(rules_for(valid_from=0, observations=0, expires_at=4294967295), ["stale"])
        broken = report()
        del broken["ask"]
        self.assertEqual(check([broken]), [(1, "shape", "error")])
        self.assertEqual(rules_for(fee=7, extra="x"), [])
        self.assertTrue(is_feed_id(FEED.upper().replace("0X", "0x")) and not is_feed_id(FEED[:-1]))
        self.assertTrue(is_timestamp(0) and not is_timestamp(1.5))
        self.assertEqual((parse_big("-7"), parse_big("007"), parse_big("+7")), (-7, 7, None))

    def test_time_rules_and_boundaries(self) -> None:
        self.assertEqual(rules_for(valid_from=NOW + 1, observations=NOW + 1), ["not-yet-valid", "future"])
        self.assertEqual(rules_for(valid_from=NOW, observations=NOW), [])
        self.assertEqual(rules_for(observations=NOW + 1, valid_from=NOW), ["future"])
        self.assertEqual(rules_for(expires_at=NOW), [])
        self.assertEqual(rules_for(expires_at=NOW - 1), ["expired"])
        self.assertEqual(rules_for(observations=NOW - 60, valid_from=NOW - 60), [])
        self.assertEqual(rules_for(observations=NOW - 61, valid_from=NOW - 61), ["stale"])
        self.assertEqual(rules_for(observations=NOW - 61, valid_from=NOW - 61, expires_at=NOW - 5), ["stale", "expired"])
        self.assertEqual(check([report(observations=NOW - 5, valid_from=NOW - 5)], now=NOW - 5 + 60), [])
        self.assertEqual(check([report()], pol=policy(max_report_age_s=0), now=1699999950), [])
        self.assertEqual(check([report()], pol=policy(max_report_age_s=0), now=1699999951), [(1, "stale", "error")])

    def test_feed_rules(self) -> None:
        self.assertEqual(rules_for(feed_id=UNEXPECTED), ["unexpected-feed"])
        self.assertEqual(rules_for(feed_id=V8), ["feed-version"])
        other_v8 = "0x0008" + "e5" * 30
        self.assertEqual(rules_for(feed_id=other_v8), ["unexpected-feed", "feed-version"])
        self.assertEqual(rules_for(feed_id=FEED.replace("a1", "A1")), [])
        self.assertTrue(feed_version_ok(FEED) and not feed_version_ok(V8))
        upper = policy(expected_feed_ids=[FEED.replace("a1", "A1")])
        self.assertEqual(check([report()], pol=upper), [])

    def test_price_band_and_dex_state(self) -> None:
        self.assertEqual(rules_for(bid=str(int(PRICE) + 1)), ["price-range"])
        self.assertEqual(rules_for(ask=str(int(PRICE) - 1)), ["price-range"])
        self.assertEqual(rules_for(bid=PRICE, ask=PRICE), [])
        self.assertEqual(check([report(price="0", bid="-1", ask="1")]), [(1, "non-positive-price", "warn")])
        self.assertEqual(check([report(price="-3", bid="-4", ask="-2")]), [(1, "non-positive-price", "warn")])
        self.assertEqual(rules_for(price="0", bid="0", ask="0"), ["non-positive-price"])
        flat = dict(feed_id=DEX, price="30", bid="30", ask="30")
        self.assertEqual(rules_for(**flat), [])
        self.assertEqual(rules_for(**dict(flat, bid="29")), ["dex-state"])
        self.assertEqual(rules_for(**dict(flat, ask="31")), ["dex-state"])
        self.assertEqual(rules_for(**dict(flat, bid="31", ask="29")), ["price-range", "dex-state"])
        self.assertEqual(check([report(price="0", bid="-1", ask="1")] + [report(valid_from=1699999951, observations=1699999960)]), [(1, "non-positive-price", "warn")])
        code, out, err = cli("bad.jsonl")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("line 7: non-positive-price: warning: price is not above 0", out)

    def test_replay_order_and_window_gap(self) -> None:
        first = report()
        same = report()
        older = report(observations=1699999940, valid_from=1699999940)
        later = report(valid_from=1699999951, observations=1699999960)
        self.assertEqual(check([first, same]), [(2, "replay", "error")])
        self.assertEqual(check([first, older]), [(2, "out-of-order", "error")])
        self.assertEqual(check([first, later]), [])
        gap = report(valid_from=1699999955, observations=1699999960)
        self.assertEqual(check([first, gap]), [(2, "window-gap", "info")])
        self.assertEqual(check([first, report(valid_from=1699999950, observations=1699999960)]), [(2, "window-gap", "info")])
        other = report(feed_id=OTHER)
        self.assertEqual(check([first, other]), [])
        rejected = report(observations=1699999990, valid_from=1699999990, expires_at=NOW - 1)
        self.assertEqual(check([first, rejected, report(valid_from=1699999951, observations=1699999960)]), [(2, "expired", "error"), (2, "window-gap", "info")])
        self.assertEqual(check([first, rejected, report(valid_from=1699999951, observations=1699999990)]), [(2, "expired", "error"), (2, "window-gap", "info")])
        self.assertEqual(check([first, first, first]), [(2, "replay", "error"), (3, "replay", "error")])
        code, out, err = cli("replay.jsonl")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("line 2: replay: observations equals the previous accepted report for this feed", out)
        self.assertIn("line 4: window-gap: info: valid_from is 5 seconds after the previous accepted observations, not 1", out)
        info_only = check([first, gap])
        self.assertEqual([s for _, _, s in info_only], ["info"])

    def test_malformed_lines_do_not_stop_the_run(self) -> None:
        lines = ["{bad json", "", "[1]", "null", '{"a": 1, "a": 2}', '{"price": NaN}', '{"valid_from": 1.5}', json.dumps(report()), json.dumps(report(valid_from=1699999951, observations=1699999950))]
        parsed = parse_policy(json.dumps(policy()).encode("utf-8"))
        found = [(n, r) for n, r, _, _ in evaluate(lines, parsed, NOW)]
        self.assertEqual(found, [(1, "shape"), (2, "shape"), (3, "shape"), (4, "shape"), (5, "shape"), (6, "shape"), (7, "shape"), (9, "shape")])
        deep = "[" * 100000
        self.assertEqual([r for _, r, _, _ in evaluate([deep], parsed, NOW)], ["shape"])
        self.assertEqual(split_lines(b"a" + bytes([13, 10]) + b"b" + bytes([10])), ["a", "b"])
        self.assertEqual(split_lines(bytes([10])), [""])

    def test_policy_and_argument_errors_exit_two(self) -> None:
        def pol(**changes: Any) -> bytes:
            return json.dumps(policy(**changes)).encode("utf-8")

        cases = [
            (parse_policy, b"{bad", "the text is not valid JSON"),
            (parse_policy, b"[]", "the root must be a JSON object"),
            (parse_policy, json.dumps({"max_report_age_s": 5}).encode("utf-8"), "the key expected_feed_ids is missing"),
            (parse_policy, json.dumps({"expected_feed_ids": []}).encode("utf-8"), "the key max_report_age_s is missing"),
            (parse_policy, pol(extra=1), "a key is not one of the three known keys"),
            (parse_policy, pol(expected_feed_ids="x"), "expected_feed_ids must be a list of feed ids"),
            (parse_policy, pol(dex_state_feed_ids=["0x12"]), "dex_state_feed_ids must be a list of feed ids"),
            (parse_policy, pol(max_report_age_s=-1), "max_report_age_s must be an integer from 0 to 4294967295"),
            (parse_policy, pol(max_report_age_s="60"), "max_report_age_s must be an integer from 0 to 4294967295"),
            (parse_policy, bytes([255, 254]), "the policy file is not UTF-8"),
            (parse_policy, b" " * 1000001, "the policy file is larger than 1,000,000 bytes"),
            (split_lines, b"", "the reports file is empty"),
            (split_lines, bytes([255]), "the reports file is not UTF-8"),
        ]
        for call, data, message in cases:
            with self.subTest(message=message):
                self.assertTrue(input_error(call, data).startswith(message), input_error(call, data))
        self.assertEqual(parse_policy(pol()), {"expected_feed_ids": [FEED, OTHER, DEX, V8], "dex_state_feed_ids": [DEX], "max_report_age_s": 60})
        self.assertEqual(parse_policy(json.dumps({"expected_feed_ids": [], "max_report_age_s": 0}).encode("utf-8"))["dex_state_feed_ids"], [])
        for text in ("", "-1", "1.5", "abc", "4294967296", " 5", "9" * 5000, "0" * 5000 + "4294967296"):
            with self.subTest(now=text):
                self.assertRaises(InputError, parse_now, text)
        self.assertEqual((parse_now("0"), parse_now("4294967295")), (0, 4294967295))
        self.assertEqual((parse_now("0" * 5000), parse_now("0" * 5000 + "1700000000")), (0, 1700000000))
        code, out, err = cli("good.jsonl", now="9" * 5000)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: --now must be whole seconds"))
        code, out, err = cli("good.jsonl", "bad_policy.json")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: " + sample("bad_policy.json") + ": expected_feed_ids must be a list of feed ids (0x and 64 hex digits)" + chr(10))
        code, out, err = cli("good.jsonl", now="soon")
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: --now must be whole seconds"))
        self.assertEqual(run(["--reports", sample("missing.jsonl"), "--policy", sample("policy.json"), "--now", "1"])[:2], [2, ""])
        usage = "error: expected --reports FILE --policy FILE --now SECONDS" + chr(10)
        for args in ([], ["--bogus"], ["--reports", "a", "--policy", "b"], ["--reports", "a", "--reports", "b", "--now", "1"], ["--reports", "", "--policy", "b", "--now", "1"], ["a", "b", "c", "d", "e", "f"]):
            with self.subTest(args=args):
                self.assertEqual(run(args), [2, "", usage])

    def test_sample_output_and_ascii(self) -> None:
        code, out, err = cli("replay.jsonl")
        lines = out.split(chr(10))
        self.assertEqual(lines[-3], "reports: 10, errors: 12, warnings: 0, info: 1")
        self.assertEqual(lines[-2], NOTE)
        self.assertTrue(all(32 <= ord(ch) < 127 for ch in out.replace(chr(10), "")))
        code, out, err = cli("bad.jsonl")
        self.assertEqual(out.split(chr(10))[0], "line 1: not-yet-valid: valid_from is after now")
        self.assertEqual(out.split(chr(10))[-3], "reports: 9, errors: 8, warnings: 1, info: 0")
        code, out, err = cli("good.jsonl", now="1700000000")
        self.assertEqual(code, 0)
