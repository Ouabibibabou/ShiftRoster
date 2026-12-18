import unittest
from pathlib import Path

from shiftroster.domain import parse_event
from shiftroster.solver import solve
from shiftroster.web import build_schedule

VOLUNTEER_COLUMNS = "volunteer_id,name,roles,available_from,available_to\n"
SHIFT_COLUMNS = "shift_id,role,start,end,required\n"
DEMO = Path(__file__).resolve().parents[1] / "shiftroster" / "demo"


def event(people, shifts):
    return parse_event(VOLUNTEER_COLUMNS + people, SHIFT_COLUMNS + shifts)


class SchedulingTests(unittest.TestCase):
    def test_role_and_full_availability_required(self):
        roster = event("a,A,Check-in,08:00,09:00\na,A,Check-in,09:30,10:00\n"
                       "b,B,Support,08:00,10:00\nc,C,CHECK-IN,08:00,10:00\n",
                       "s,Check-in,08:00,10:00,2\n")
        self.assertEqual(solve(roster).assignments, {("s", "c")})

    def test_touching_assignments_allowed_but_overlaps_forbidden(self):
        roster = event("a,A,Lead,08:00,12:00\n",
                       "early,Lead,08:00,09:00,1\nlate,Lead,09:00,10:00,1\nclash,Lead,08:30,09:30,1\n")
        self.assertEqual(solve(roster).assignments, {("early", "a"), ("late", "a")})

    def test_repair_keeps_unaffected_assignments(self):
        roster = event("a,A,Lead,08:00,12:00\nb,B,Lead,08:00,12:00\nc,C,Lead,08:00,12:00\n",
                       "early,Lead,08:00,09:00,1\nlate,Lead,09:00,10:00,1\n")
        baseline = frozenset({("early", "a"), ("late", "b")})
        repaired = solve(roster, baseline=baseline, absent=frozenset({"a"}))
        self.assertTrue(repaired.optimal)
        self.assertIn(("late", "b"), repaired.assignments)
        self.assertEqual(len(repaired.assignments), 2)
        self.assertNotIn(("early", "a"), repaired.assignments)

    def test_coverage_outranks_keeper_when_reassignment_is_needed(self):
        roster = event("a,A,Lead,08:00,12:00\nb,B,Lead|Check-in,08:00,12:00\nc,C,Check-in,08:00,12:00\n",
                       "check,Check-in,08:00,10:00,1\nlead,Lead,08:00,10:00,1\n")
        baseline = frozenset({("check", "b"), ("lead", "a")})
        repaired = solve(roster, baseline=baseline, absent=frozenset({"a"}))
        self.assertEqual(repaired.assignments, {("check", "c"), ("lead", "b")})

    def test_demo_has_a_full_baseline_and_explicit_unfillable_shift(self):
        data = {f"{name}_csv": (DEMO / f"{name}.csv").read_text(encoding="utf-8-sig")
                for name in ("volunteers", "shifts")}
        baseline = build_schedule(data)
        self.assertEqual((baseline["filled"], baseline["required"]), (13, 13))
        data.update(baseline=baseline["assignments"], absent=["v02"])
        repaired = build_schedule(data)
        self.assertEqual((repaired["filled"], repaired["changed"], repaired["added"]), (12, 1, 0))
        self.assertEqual(next(s for s in repaired["shifts"] if s["gap"])["id"], "lead-am")

    def test_rejects_invalid_input_and_stale_baseline(self):
        with self.assertRaisesRegex(ValueError, "line 2"):
            event("a,A,Lead,08:00,12:00\n", "s,Lead,11:00,10:00,1\n")
        roster = event("a,A,Lead,08:00,12:00\n", "s,Lead,09:00,10:00,1\n")
        with self.assertRaisesRegex(ValueError, "baseline assignment"):
            solve(roster, baseline=frozenset({("old-shift", "a")}))
