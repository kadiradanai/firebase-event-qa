# firebase-event-qa

Check the Firebase Analytics events your Android app sends against a spec, and get a PASS/FAIL report you can attach to a ticket.

![Terminal output](docs/terminal.png)

## The problem

Analytics events break without anyone noticing. A param gets renamed, `currency` goes missing from `add_to_cart`, or a button stops sending its event after a refactor. The dashboards stay up and the numbers are just wrong, and nobody finds out until weeks of data are lost.

The usual manual QA goes like this: open DebugView or scroll through `adb logcat`, compare each event with the tracking plan in a spreadsheet by eye, then write up what you found. That is slow, error-prone, and hard to repeat on every build.

This tool automates the comparison:

1. Capture the Firebase debug lines from logcat (live from a device, or from a saved file).
2. Describe the events you expect in a small JSON spec.
3. Get a terminal summary plus a single-file HTML report showing which events passed, which failed, and why.

## Quick start (no device needed)

Requires Python 3.9+. No third-party packages.

```bash
git clone https://github.com/kadiradanai/firebase-event-qa.git
cd firebase-event-qa
python3 -m firebase_event_qa demo --open
```

This runs against a bundled sample capture ([examples/demo_logcat.txt](examples/demo_logcat.txt)) and spec ([examples/demo_spec.json](examples/demo_spec.json)). The demo is set up to fail three checks on purpose so you can see what the report looks like when something is wrong.

## HTML report

A single self-contained file with no external assets, so it can be attached to a Jira ticket or sent over Slack. It follows the system light/dark theme. ([sample](docs/demo_report.html))

![HTML report](docs/report.png)

The report has three sections:

- **Spec results:** status per expected event, how many times it fired, and the failure reasons. Expand a row to see the matching event's params, or the closest one if nothing matched.
- **Captured but not in spec:** events the app sent that the plan doesn't mention, such as typos and leftovers.
- **Event timeline:** every captured event in order, with its logcat line number.

## Usage

### Check a saved logcat file

```bash
python3 -m firebase_event_qa check --log capture.txt --spec my_spec.json --html report.html
```

The exit code is `0` when everything passes, `1` when any check fails and `2` on a usage error, so the tool can run as a CI or pre-release gate.

### Capture live from a device

```bash
python3 -m firebase_event_qa live --spec my_spec.json --package com.example.app --duration 120 --html report.html
```

This turns on verbose Firebase logging (`log.tag.FA`, `log.tag.FA-SVC`), clears logcat and enables DebugView for `--package`. It then streams events to the terminal while you use the app. It stops after `--duration` seconds or on Ctrl-C, saves the raw log and runs the check. You need `adb` (Android platform-tools) on your PATH and a device with USB debugging enabled.

To capture by hand instead:

```bash
adb shell setprop log.tag.FA VERBOSE
adb shell setprop log.tag.FA-SVC VERBOSE
adb logcat -v threadtime -s FA FA-SVC > capture.txt
```

## Spec format

```json
{
  "name": "Checkout flow v1.4",
  "strict_params": false,
  "events": [
    { "name": "screen_view", "params": { "screen_name": "Home" } },
    {
      "name": "purchase",
      "max_count": 1,
      "params": {
        "transaction_id": { "pattern": "^T-\\d{6}$" },
        "currency":       { "one_of": ["USD", "EUR"] },
        "value":          { "type": "number", "min": 0.01 },
        "coupon":         { "type": "string", "optional": true },
        "items":          { "type": "array" }
      }
    },
    { "name": "app_exception", "absent": true }
  ]
}
```

**Event options**

| Key | Meaning |
|---|---|
| `name` | Event name, matched exactly (`purchase`, not `purchase(_pur)`) |
| `params` | Param rules (see below) |
| `min_count` | At least this many valid instances (default `1`) |
| `max_count` | Fail if the event fires more often than this, for example duplicate purchases |
| `absent` | `true` means the event must **not** fire |
| `strict_params` | Fail on params that aren't in the spec. SDK params (`ga_*`, `_*`) are ignored |
| `description` | Free text shown in the HTML report |

**Param rules**

A plain value is shorthand for `equals`: `"screen_name": "Home"`. Otherwise use an object with any of these keys:

| Key | Example |
|---|---|
| `type` | `string`, `number`, `integer`, `boolean`, `array`, `any` |
| `equals` | `{ "equals": "Home" }` |
| `one_of` | `{ "one_of": ["email", "google"] }` |
| `pattern` | `{ "pattern": "^SKU-\\d+$" }` (regex search) |
| `min` / `max` | `{ "type": "number", "min": 0 }` |
| `optional` | `{ "optional": true }`. Not required, but checked if present |

An event passes if **at least one** of its instances satisfies every rule. If none do, the report shows the instance with the fewest problems. YAML specs (`.yaml` / `.yml`) work too if `pyyaml` is installed.

## How it works

With verbose logging on, the Firebase SDK prints every event twice:

```
I FA      : Logging event (FE): add_to_cart(_add), Bundle[{ga_event_origin(_o)=app, currency=USD, value=19.99, items=[Bundle[{...}]]}]
V FA-SVC  : Logging event: origin=app,name=add_to_cart(_add),params=Bundle[{...}]
```

- The parser reads both line shapes in the `threadtime`, `time` and `brief` logcat formats. It strips the short aliases (`(_add)`, `(_o)`) and turns the `Bundle[...]` text into typed values, including nested `items` arrays.
- To avoid double counting, it uses one source: the app-side `(FE)` lines when present, otherwise `FA-SVC`. Use `--source fe|svc|all` to override this.
- The checker compares each spec event with every captured instance. The two reporters (terminal and HTML) render the same result.

```
firebase_event_qa/
  logcat.py       parse logcat lines, live adb capture
  spec.py         load/validate the JSON/YAML spec
  checker.py      compare events with the spec -> PASS/FAIL
  report_term.py  terminal summary
  report_html.py  single-file HTML report
  cli.py          demo / check / live commands
```

## Tests

```bash
python3 -m unittest -v
```

## Roadmap

- **iOS (planned):** read events from the Firebase debug output in the Xcode console / `xcrun simctl spawn booted log stream`, then reuse the same spec and reports.
- Import the spec from a CSV tracking plan.
- JUnit XML output for CI dashboards.

## License

[MIT](LICENSE)
