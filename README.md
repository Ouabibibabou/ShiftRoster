# ShiftRoster

ShiftRoster builds a volunteer schedule for a one-day event from two CSV files. When a volunteer becomes unavailable, it fills as many positions as possible while keeping as many original assignments as it can. The browser shows who was added, who was removed and which positions still need coverage.

## Run locally

Use Python 3.11 or 3.12. From the project root in Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m shiftroster
```

On macOS or Linux:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m shiftroster
```

Open `http://127.0.0.1:8000`. Use `--port 8001` if you need another port. The app binds to the loopback interface. It serves its assets locally and holds the current session in browser memory. Export the current roster before refreshing or closing the page.

## Try the sample event

The sample has 12 volunteers, eight shifts and 13 requested positions.

1. Open the app to see the generated baseline. All 13 positions can be filled.
2. Select **Morgan Roy** in **Unavailable for the day**, then choose **Find coverage**. The morning shift lead position opens because Morgan is the only qualified volunteer available for that shift. The other 12 assignments stay in place.
3. Choose **Restore baseline**. Mark Alex Nguyen unavailable. A qualified substitute can cover the morning check-in assignment. Review the added and removed assignments, then export the CSV.

Multiple absences accumulate until you restore the baseline or generate a new one. Every repair compares against the original baseline. The **Original assignments changed** metric counts baseline shift–volunteer pairs removed, including unavailable volunteers. The CSV labels newly assigned volunteers `ADDED`, baseline removals `REMOVED`, and each uncovered position `OPEN`.

## CSV input

Download both sample files from the app or use the fixtures in [`shiftroster/demo`](shiftroster/demo/). Save input as UTF-8 CSV. Include the column names below. Times use a 24-hour `HH:MM` format and belong to the same day.

**`volunteers.csv`**

```csv
volunteer_id,name,roles,available_from,available_to
v01,Maya Chen,Check-in|Shift lead,09:00,12:00
v01,Maya Chen,Check-in|Shift lead,13:00,16:00
v02,Morgan Roy,Shift lead,08:00,12:00
```

Give each person a stable, unique ID. Separate qualified roles with `|`. Use multiple rows with the same ID, name and roles for separate availability windows. Role matching ignores case.

**`shifts.csv`**

```csv
shift_id,role,start,end,required
registration,Check-in,09:00,11:30,2
supervision,Shift lead,09:00,12:00,1
```

A shift needs a unique ID and requests 1–25 volunteers. The app supports up to 100 volunteers and 100 shifts per event. A volunteer must be available for the entire shift and may work consecutive shifts when one ends at the next shift's start.

## Optimization model

`solver.py` creates a CP-SAT Boolean variable for each eligible shift–volunteer pair. Optional intervals enforce that a volunteer's shifts do not overlap. For each shift, the number of assigned volunteers plus its unfilled positions equals its staffing requirement. Unavailable volunteers are excluded from all assignments for the day.

The objective first minimizes unfilled positions and then maximizes retained baseline assignments. The solver minimizes `(baseline_size + 1) × open_positions − retained_assignments`. One empty position costs more than the maximum possible benefit from keeping all baseline assignments. With no baseline, only coverage affects the score. Equally good solutions can have different assignments. The prototype does not model fairness, breaks or multi-day scheduling.

The solver has a five-second limit. The UI distinguishes an optimal solution from a feasible one whose optimality was not proven within the limit.

See the [OR-Tools employee scheduling guide](https://developers.google.com/optimization/scheduling/employee_scheduling) for related CP-SAT modeling examples.

## Verify

```sh
python -m unittest discover -s tests -v
```

Use the same Python environment as the app. The tests cover eligibility, overlaps, preserving baseline assignments, prioritizing coverage, impossible coverage and the sample event.
