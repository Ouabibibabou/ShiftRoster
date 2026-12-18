"""Build initial schedules and repair an existing roster with CP-SAT."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from ortools.sat.python import cp_model

from .domain import Event, eligible

Assignment = tuple[str, str]  # (shift_id, volunteer_id)


class SolveUnavailable(RuntimeError):
    """The solver did not return a usable result within its time limit."""


@dataclass(frozen=True)
class Schedule:
    assignments: frozenset[Assignment]
    optimal: bool


def validate_baseline(event: Event, baseline: frozenset[Assignment]) -> None:
    shifts = {shift.id: shift for shift in event.shifts}
    volunteers = {volunteer.id: volunteer for volunteer in event.volunteers}
    totals: Counter[str] = Counter()
    by_volunteer = defaultdict(list)
    for shift_id, volunteer_id in baseline:
        shift, volunteer = shifts.get(shift_id), volunteers.get(volunteer_id)
        if shift is None or volunteer is None or not eligible(volunteer, shift):
            raise ValueError("A baseline assignment does not match the current CSV files.")
        totals[shift_id] += 1
        if totals[shift_id] > shift.required:
            raise ValueError("The baseline exceeds staffing requirements.")
        by_volunteer[volunteer_id].append(shift)
    for assigned in by_volunteer.values():
        ordered = sorted(assigned, key=lambda shift: shift.start)
        if any(left.end > right.start for left, right in zip(ordered, ordered[1:])):
            raise ValueError("The baseline contains overlapping assignments.")


def solve(event: Event, *, baseline: frozenset[Assignment] = frozenset(),
          absent: frozenset[str] = frozenset()) -> Schedule:
    validate_baseline(event, baseline)
    if absent - {volunteer.id for volunteer in event.volunteers}:
        raise ValueError("An unavailable volunteer ID does not match the current CSV files.")

    model = cp_model.CpModel()
    assignments = {}
    intervals = defaultdict(list)
    gaps = []
    for shift in event.shifts:
        staff = []
        for volunteer in event.volunteers:
            if volunteer.id in absent or not eligible(volunteer, shift):
                continue
            key = shift.id, volunteer.id
            presence = model.new_bool_var(f"assignment[{len(assignments)}]")
            assignments[key] = presence
            staff.append(presence)
            intervals[volunteer.id].append(model.new_optional_fixed_size_interval_var(
                shift.start, shift.end - shift.start, presence, f"interval[{len(assignments)}]"
            ))
        gap = model.new_int_var(0, shift.required, f"gap[{len(gaps)}]")
        model.add(sum(staff) + gap == shift.required)
        gaps.append(gap)
    for slots in intervals.values():
        if len(slots) > 1:
            model.add_no_overlap(slots)

    # A one-seat improvement outweighs every possible change to the baseline.
    kept = [variable for key, variable in assignments.items() if key in baseline]
    model.minimize((len(baseline) + 1) * sum(gaps) - sum(kept))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5
    solver.parameters.num_search_workers = 1
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise SolveUnavailable("No schedule was found in the solve window. Try a smaller event.")
    selected = frozenset(key for key, variable in assignments.items() if solver.value(variable))
    return Schedule(selected, status == cp_model.OPTIMAL)
