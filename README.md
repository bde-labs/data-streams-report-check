# data-streams-report-check

Check made-up, already-decoded Chainlink Data Streams v3 reports for feed, time, price band, and replay rules.

[![Checks](https://github.com/bde-labs/data-streams-report-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/data-streams-report-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/data-streams-report-check data-streams-report-check --reports reports.jsonl --policy policy.json --now 1700000000

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/data-streams-report-check
data-streams-report-check --reports reports.jsonl --policy policy.json --now 1700000000

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/data-streams-report-check.git && cd data-streams-report-check
python3 -B -m data_streams_report_check --reports samples/good.jsonl --policy samples/policy.json --now 1700000000
```

The bundled sample exits 0:

```
reports: 5, errors: 0, warnings: 0, info: 0
note: decision support on already-decoded fields; not an audit, no signature or ABI check, and no statement about any price
```

This is an offline checker for a file of already-decoded Chainlink Data Streams v3 reports (saved as JSON lines) and a small policy file. It applies the checks a consumer contract is expected to make before it trusts a report: right stream, report started, not expired, not too old, not a replay, and bid, price and ask in order. It decodes no ABI, verifies no signature and calls no network. The sample reports are invented: made-up feed ids and round-number prices, no real report bytes, key or contract address. The `bid <= price <= ask`, feed-version, time and replay rules come from the example consumer in Chainlink's agent skill (`chainlink-data-streams-skill`, `onchain-verification.md`), not from the verifier contract itself, and `max_report_age_s` is an application choice with no vendor default. No vendor text is copied.

## Use

    python3 -B -m data_streams_report_check --reports reports.jsonl --policy policy.json --now 1700000000
    bash check

`--reports` is one JSON object per line, in the order a consumer would see them, with `feed_id` (0x and 64 hex digits), `valid_from`, `observations`, `expires_at` (integers from 0 to 4294967295) and `price`, `bid`, `ask` (integers written as strings, inside the signed 192-bit range). Other fields, such as fees, are ignored. `--policy` is a JSON object with `expected_feed_ids` (list), `max_report_age_s` (integer from 0 to 4294967295) and optional `dex_state_feed_ids` (list). `--now` is whole seconds in digits only. Feed ids are compared without regard to letter case.

Output is one line per finding, `line N: <rule>: <message>` (a warning or info message starts with `warning:` or `info:`), then `reports: N, errors: E, warnings: W, info: I` and a fixed note line. Exit 0 when there is no error (warnings and info lines do not change it), 1 when there is at least one error, 2 for a usage problem, a bad `--now`, an unreadable, empty, over-1,000,000-byte or non-UTF-8 file, or a bad policy (one stderr line `error: <file>: <reason>`, nothing on stdout). A malformed report line is a `shape` error that names the line and does not stop the run. Messages never repeat text from the files.

## Rules

- `shape`: all seven fields present and well formed, and `valid_from` not greater than `observations`. An empty line, invalid JSON, a repeated key, NaN or a number with a fraction or exponent, or a line that is not an object is also `shape`. A line with a shape error gets no other check and is not accepted.
- `time` (with `--now`): `not-yet-valid` when `valid_from > now`; `future` when `observations > now`; `stale` when `observations + max_report_age_s < now`; `expired` when `expires_at < now`. So `expires_at == now` passes, `expires_at == now - 1` fails, `observations + max_report_age_s == now` passes and one second older fails.
- `feed`: `unexpected-feed` when the feed id is not in `expected_feed_ids`; `feed-version` when its first two bytes are not 0x0003 (a v3 report data starts with its feed id).
- `band`: `price-range` when `bid > price` or `price > ask`; `non-positive-price` is a warning when `price <= 0` (an application choice, no vendor rule requires a positive price); for a feed in `dex_state_feed_ids`, `dex-state` unless `price == bid == ask`.
- `replay`, per feed in file order, against the last accepted report of that feed (a report with no error line is accepted): `replay` when `observations` is equal, `out-of-order` when it is smaller. Otherwise an info line `window-gap` when `valid_from` is not exactly one second after the previous accepted `observations` (windows can be wider than one second).

## Open facts and the choices made here

Whether the verifier contract itself rejects expired reports was not found. Whether every schema's feed id prefix equals its version was not checked; the prefix rule here is for v3 only. The right `max_report_age_s` for any use is not known. Out of scope: other schemas (v2, v8, v10, v11, v14), ABI decoding, signature checks, fee handling, source scanning of Solidity or Solana, live fetches and any price or trading judgement.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/data-streams-report-check/issues) or start a [discussion](https://github.com/bde-labs/data-streams-report-check/discussions). Run `bash check` from the repository root to verify all tests offline.
