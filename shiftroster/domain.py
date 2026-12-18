"""CSV input and validated event data for ShiftRoster."""

import csv
import io
import re
from dataclasses import dataclass

CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z")
HEADERS = {
    "volunteers": ("volunteer_id", "name", "roles", "available_from", "available_to"),
    "shifts": ("shift_id", "role", "start", "end", "required"),
}


@dataclass(frozen=True)
class Volunteer:
    id: str
    name: str
    roles: frozenset[str]
    windows: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Shift:
    id: str
    role: str
    start: int
    end: int
    required: int


@dataclass(frozen=True)
class Event:
    volunteers: tuple[Volunteer, ...]
    shifts: tuple[Shift, ...]


def _clock(value: str) -> int:
    if not CLOCK.fullmatch(value):
        raise ValueError(f"Expected a time in HH:MM format, received {value!r}.")
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def clock_text(minutes: int) -> str:
    return f"{minutes // 60:02}:{minutes % 60:02}"


def _interval(start: str, end: str) -> tuple[int, int]:
    times = _clock(start), _clock(end)
    if times[0] >= times[1]:
        raise ValueError("End time must be after start time on the same day.")
    return times


def _rows(text: str, kind: str):
    if not isinstance(text, str) or len(text) > 96_000:
        raise ValueError(f"Upload a {kind} CSV under 96,001 characters.")
    columns = HEADERS[kind]
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    try:
        header = tuple(cell.strip() for cell in next(reader, []))
        if len(header) != len(columns) or set(header) != set(columns):
            raise ValueError(f"{kind}.csv must have these columns: {', '.join(columns)}.")
        row_count = 0
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            row_count += 1
            if row_count > 500 or len(row) != len(columns) or any(len(cell) > 256 for cell in row):
                raise ValueError(f"Invalid row length or row limit exceeded in {kind}.csv, line {reader.line_num}.")
            yield reader.line_num, dict(zip(header, (cell.strip() for cell in row)))
        if not row_count:
            raise ValueError(f"{kind}.csv needs at least one data row.")
    except csv.Error as error:
        raise ValueError(f"Invalid CSV in {kind}.csv, line {reader.line_num}.") from error


def _merge(windows: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return tuple(merged)


def parse_event(volunteer_csv: str, shift_csv: str) -> Event:
    identities: dict[str, tuple[str, frozenset[str]]] = {}
    availability: dict[str, list[tuple[int, int]]] = {}
    for number, row in _rows(volunteer_csv, "volunteers"):
        try:
            volunteer_id, name = row["volunteer_id"], row["name"]
            roles = frozenset(role.strip().casefold() for role in row["roles"].split("|") if role.strip())
            if not volunteer_id or not name or not roles:
                raise ValueError("ID, name and at least one role are required.")
            identity = (name, roles)
            if volunteer_id in identities and identities[volunteer_id] != identity:
                raise ValueError("Repeated IDs must use the same name and roles.")
            identities[volunteer_id] = identity
            availability.setdefault(volunteer_id, []).append(_interval(row["available_from"], row["available_to"]))
        except ValueError as error:
            raise ValueError(f"volunteers.csv line {number}: {error}") from error
    shifts = {}
    for number, row in _rows(shift_csv, "shifts"):
        try:
            shift_id, role = row["shift_id"], row["role"]
            if not shift_id or shift_id in shifts or not role:
                raise ValueError("A unique shift ID and a role are required.")
            required = row["required"]
            if not re.fullmatch(r"[0-9]{1,2}", required) or not 1 <= int(required) <= 25:
                raise ValueError("Required staffing must be an integer from 1 to 25.")
            start, end = _interval(row["start"], row["end"])
            shifts[shift_id] = Shift(shift_id, role, start, end, int(required))
        except ValueError as error:
            raise ValueError(f"shifts.csv line {number}: {error}") from error
    if len(identities) > 100 or len(shifts) > 100:
        raise ValueError("One event supports up to 100 volunteers and 100 shifts.")
    volunteers = tuple(Volunteer(key, name, roles, _merge(availability[key]))
                       for key, (name, roles) in sorted(identities.items()))
    return Event(volunteers, tuple(sorted(shifts.values(), key=lambda shift: (shift.start, shift.end, shift.id))))


def eligible(volunteer: Volunteer, shift: Shift) -> bool:
    return shift.role.casefold() in volunteer.roles and any(
        start <= shift.start and shift.end <= end for start, end in volunteer.windows
    )
