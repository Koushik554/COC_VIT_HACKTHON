"""Village Room upgrade scheduler (OR-Tools CP-SAT). Owner: M3 (P3).

Rules the solver enforces:
- builder upgrades: at most `builders` running at once
- lab upgrades: one at a time, not before the lab is free
- hero upgrades (hero can't fight while upgrading): never overlap a war day (CWL lock)
- everything must finish inside the horizon (default 14 days); what doesn't fit is reported
Objective: schedule as much priority as possible, and high priority items as early as possible.

`verify()` re-checks a schedule in plain Python. The Chief Reviewer uses it, so a solver bug
(or a tampered schedule) can't slip through.
"""
from __future__ import annotations

from dataclasses import dataclass

from ortools.sat.python import cp_model

HORIZON_HOURS = 14 * 24


@dataclass
class Task:
    id: str
    label: str
    resource: str  # "builder" | "lab"
    hours: int
    priority: int
    hero: bool = False


def _overlaps(a0: int, a1: int, b0: int, b1: int) -> bool:
    return a0 < b1 and b0 < a1


def solve(tasks: list[Task], builders: int, lab_free_at: int, war_windows: list[tuple[int, int]],
          horizon: int = HORIZON_HOURS, time_limit: float = 5.0) -> dict:
    m = cp_model.CpModel()
    wars = [m.NewIntervalVar(s, e - s, e, f"war_{i}") for i, (s, e) in enumerate(war_windows)]
    v = {}
    unscheduled = []
    for t in tasks:
        earliest = lab_free_at if t.resource == "lab" else 0
        if t.hours > horizon - earliest or (t.resource == "builder" and builders == 0):
            unscheduled.append({"id": t.id, "reason": "does not fit in the planning window"})
            continue
        present = m.NewBoolVar(f"p_{t.id}")
        start = m.NewIntVar(earliest, horizon - t.hours, f"s_{t.id}")
        end = m.NewIntVar(earliest + t.hours, horizon, f"e_{t.id}")
        iv = m.NewOptionalIntervalVar(start, t.hours, end, present, f"i_{t.id}")
        if t.hero and wars:
            m.AddNoOverlap([iv] + wars)
        v[t.id] = (t, present, start, end, iv)

    builder_ivs = [x[4] for x in v.values() if x[0].resource == "builder"]
    if builder_ivs:
        m.AddCumulative(builder_ivs, [1] * len(builder_ivs), builders)
    m.AddNoOverlap([x[4] for x in v.values() if x[0].resource == "lab"])

    big = horizon + 1  # scheduling an item always beats finishing another one earlier
    m.Maximize(sum(t.priority * big * p - t.priority * e for t, p, _, e, _ in v.values()))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = 4
    status = solver.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"status": "no_solution", "schedule": [], "unscheduled": unscheduled + [
            {"id": t.id, "reason": "solver found no schedule"} for t, *_ in v.values()]}

    schedule = []
    for t, p, s, e, _ in v.values():
        if not solver.Value(p):
            unscheduled.append({"id": t.id, "reason": "no free builder/lab time in the window"})
            continue
        start, end = solver.Value(s), solver.Value(e)
        # would starting right now have hit a war day? then the war lock is what pushed it back
        moved_for_war = t.hero and start > 0 and any(_overlaps(0, t.hours, a, b) for a, b in war_windows)
        schedule.append({"id": t.id, "label": t.label, "resource": t.resource, "start_hour": start,
                         "end_hour": end, "hero": t.hero, "priority": t.priority,
                         "moved_for_war": bool(moved_for_war)})
    _assign_lanes(schedule)
    schedule.sort(key=lambda x: (x["start_hour"], x["resource"], x["lane"]))
    return {"status": "optimal" if status == cp_model.OPTIMAL else "feasible",
            "schedule": schedule, "unscheduled": unscheduled}


def _assign_lanes(schedule: list[dict]) -> None:
    """Give each builder task a builder number (1..N) for the timeline; lab tasks get lane 1."""
    lanes_free_at: list[int] = []
    for item in sorted(schedule, key=lambda x: x["start_hour"]):
        if item["resource"] == "lab":
            item["lane"] = 1
            continue
        for i, free in enumerate(lanes_free_at):
            if free <= item["start_hour"]:
                lanes_free_at[i] = item["end_hour"]
                item["lane"] = i + 1
                break
        else:
            lanes_free_at.append(item["end_hour"])
            item["lane"] = len(lanes_free_at)


def verify(schedule: list[dict], builders: int, lab_free_at: int,
           war_windows: list[tuple[int, int]], horizon: int = HORIZON_HOURS) -> list[str]:
    """Independent re-check. Returns a list of broken rules (empty = valid)."""
    problems = []
    for it in schedule:
        if not 0 <= it["start_hour"] < it["end_hour"] <= horizon:
            problems.append(f"{it['id']}: outside the planning window")
        if it["hero"]:
            for a, b in war_windows:
                if _overlaps(it["start_hour"], it["end_hour"], a, b):
                    problems.append(f"{it['id']}: hero upgrading during a war day (hours {a}-{b})")
        if it["resource"] == "lab" and it["start_hour"] < lab_free_at:
            problems.append(f"{it['id']}: starts before the lab is free")
    points = sorted({it["start_hour"] for it in schedule})
    for p in points:
        running = [it for it in schedule if it["start_hour"] <= p < it["end_hour"]]
        if sum(it["resource"] == "builder" for it in running) > builders:
            problems.append(f"hour {p}: more builder upgrades than builders ({builders})")
        if sum(it["resource"] == "lab" for it in running) > 1:
            problems.append(f"hour {p}: two lab upgrades at once")
    return problems
