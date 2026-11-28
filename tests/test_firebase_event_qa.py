import contextlib
import io
import os
import unittest

from firebase_event_qa import logcat
from firebase_event_qa.checker import run_check
from firebase_event_qa.cli import main
from firebase_event_qa.spec import SpecError, parse_spec

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FE = ("11-28 14:02:17.300  8123  8123 I FA      : Logging event (FE): add_to_cart(_add), "
      "Bundle[{ga_event_origin(_o)=app, currency=USD, value=19.99, "
      "items=[Bundle[{item_id=SKU-1, price=19.99, quantity=1}], Bundle[{item_id=SKU-2, price=5, quantity=2}]]}]")
SVC = ("11-28 14:02:18.000  8123  8201 V FA-SVC  : Logging event: origin=app,name=add_to_cart(_add),"
       "params=Bundle[{ga_event_origin(_o)=app, currency=USD, value=19.99}]")
TIME_FMT = "11-28 14:02:17.300 I/FA      ( 8123): Logging event (FE): login, Bundle[{method=email}]"


class ParserTests(unittest.TestCase):
    def test_fe_line(self):
        ev = logcat.parse_line(FE, 7)
        self.assertEqual(ev.name, "add_to_cart")
        self.assertEqual(ev.source, "FE")
        self.assertEqual(ev.params["currency"], "USD")
        self.assertEqual(ev.params["value"], 19.99)
        self.assertEqual(ev.params["ga_event_origin"], "app")
        self.assertEqual(len(ev.params["items"]), 2)
        self.assertEqual(ev.params["items"][1], {"item_id": "SKU-2", "price": 5, "quantity": 2})

    def test_svc_line(self):
        ev = logcat.parse_line(SVC)
        self.assertEqual((ev.name, ev.source), ("add_to_cart", "SVC"))

    def test_time_format(self):
        ev = logcat.parse_line(TIME_FMT)
        self.assertEqual(ev.name, "login")
        self.assertEqual(ev.params, {"method": "email"})

    def test_noise_ignored(self):
        self.assertIsNone(logcat.parse_line("11-28 14:02:11.700  8123  8123 I FA      : App measurement initialized"))
        self.assertIsNone(logcat.parse_line("11-28 14:02:11.700  8123  8123 I Choreographer: Skipped 30 frames"))

    def test_source_dedupe(self):
        events = logcat.parse_lines([FE, SVC])
        self.assertEqual(len(logcat.choose_source(events)), 1)
        self.assertEqual(len(logcat.choose_source(events, "all")), 2)
        self.assertEqual(logcat.choose_source([logcat.parse_line(SVC)])[0].source, "SVC")


class CheckerTests(unittest.TestCase):
    def check(self, spec_events, lines):
        return run_check(parse_spec({"events": spec_events}), logcat.parse_lines(lines))

    def test_pass_and_fail(self):
        r = self.check([
            {"name": "add_to_cart", "params": {"currency": "USD", "value": {"type": "number", "min": 1}}},
            {"name": "purchase"},
        ], [FE])
        self.assertEqual([x.status for x in r.results], ["PASS", "FAIL"])
        self.assertIn("event not fired", r.results[1].reasons)
        self.assertFalse(r.ok)

    def test_param_rules(self):
        r = self.check([{"name": "add_to_cart", "params": {
            "currency": {"one_of": ["EUR"]},
            "value": {"max": 10},
            "coupon": {"type": "string"},
            "items": {"type": "string"},
        }}], [FE])
        reasons = " | ".join(r.results[0].reasons)
        for part in ("one of", "above max", "missing param 'coupon'", "should be string"):
            self.assertIn(part, reasons)

    def test_optional_and_strict(self):
        r = self.check([{"name": "add_to_cart", "strict_params": True,
                         "params": {"currency": "USD", "coupon": {"optional": True}}}], [FE])
        self.assertEqual(r.results[0].reasons, ["unexpected param(s): items, value"])

    def test_absent_and_counts(self):
        r = self.check([{"name": "add_to_cart", "absent": True},
                        {"name": "login", "max_count": 0}], [FE, TIME_FMT])
        self.assertEqual([x.status for x in r.results], ["FAIL", "FAIL"])

    def test_any_valid_instance_passes(self):
        bad = TIME_FMT.replace("method=email", "method=sms")
        r = self.check([{"name": "login", "params": {"method": "email"}}], [bad, TIME_FMT])
        self.assertEqual(r.results[0].status, "PASS")

    def test_bad_spec(self):
        with self.assertRaises(SpecError):
            parse_spec({"events": [{"params": {}}]})
        with self.assertRaises(SpecError):
            parse_spec({"events": [{"name": "x", "params": {"a": {"type": "float"}}}]})


class DemoTests(unittest.TestCase):
    def test_demo_runs(self):
        out = os.path.join(ROOT, "tests", "_demo_report.html")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code = main(["demo", "--html", out])
            self.assertEqual(code, 1)  # the demo has intentional failures
            with open(out, encoding="utf-8") as f:
                html = f.read()
            self.assertIn("transaction_id", html)
            self.assertIn("event not fired", html)
        finally:
            if os.path.exists(out):
                os.remove(out)


if __name__ == "__main__":
    unittest.main()
