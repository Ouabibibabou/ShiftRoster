"""Local web interface for ShiftRoster."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .domain import clock_text, parse_event
from .solver import SolveUnavailable, solve

ROOT = Path(__file__).parent
FILES = {
    "/": ("static/index.html", "text/html"),
    "/app.js": ("static/app.js", "text/javascript"),
    "/styles.css": ("static/styles.css", "text/css"),
    "/demo/volunteers.csv": ("demo/volunteers.csv", "text/csv"),
    "/demo/shifts.csv": ("demo/shifts.csv", "text/csv"),
}


def build_schedule(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Expected an event object.")
    event = parse_event(payload.get("volunteers_csv"), payload.get("shifts_csv"))
    baseline_values, absences = payload.get("baseline", []), payload.get("absent", [])
    if not isinstance(absences, list) or len(absences) > 100 or any(not isinstance(item, str) for item in absences):
        raise ValueError("Expected a list of volunteer IDs.")
    if not isinstance(baseline_values, list) or len(baseline_values) > 2500 or any(
        not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(item, str) for item in pair)
        for pair in baseline_values
    ):
        raise ValueError("Expected a list of baseline assignments.")
    baseline = frozenset(tuple(pair) for pair in baseline_values)
    is_repair = "baseline" in payload
    result = solve(event, baseline=baseline, absent=frozenset(absences))
    current = result.assignments
    missing = baseline - current
    people = {volunteer.id: volunteer.name for volunteer in event.volunteers}
    schedule = []
    for shift in event.shifts:
        staff = [{"id": key, "name": people[key], "added": is_repair and (shift.id, key) not in baseline}
                 for key in people if (shift.id, key) in current]
        removed = [{"id": key, "name": people[key]} for key in people if (shift.id, key) in missing]
        schedule.append({"id": shift.id, "role": shift.role, "start": clock_text(shift.start),
                         "end": clock_text(shift.end), "required": shift.required, "assigned": staff,
                         "removed": removed, "gap": shift.required - len(staff)})
    return {"volunteers": [{"id": key, "name": name} for key, name in people.items()], "shifts": schedule,
            "assignments": [list(pair) for pair in sorted(current)], "optimal": result.optimal, "repair": is_repair,
            "filled": len(current), "required": sum(shift.required for shift in event.shifts),
            "changed": len(missing) if is_repair else None,
            "added": len(current - baseline) if is_repair else None}


class Handler(BaseHTTPRequestHandler):
    def send_content(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, value):
        self.send_content(status, json.dumps(value).encode("utf-8"), "application/json")

    def do_GET(self):
        asset = FILES.get(self.path)
        if not asset:
            self.send_error(404)
            return
        file, content_type = asset
        self.send_content(200, (ROOT / file).read_bytes(), content_type)

    def do_POST(self):
        if self.path != "/api/schedule":
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "Send JSON with the application/json content type."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2_000_000:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(length), parse_constant=_reject_constant)
            result = build_schedule(data)
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        except SolveUnavailable as error:
            self.send_json(503, {"error": str(error)})
        else:
            self.send_json(200, result)


def _reject_constant(value):
    raise ValueError(f"Invalid JSON number: {value}.")


def main():
    parser = argparse.ArgumentParser(description="Run the local ShiftRoster app.")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    with HTTPServer(("127.0.0.1", options.port), Handler) as server:
        print(f"ShiftRoster is ready at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
