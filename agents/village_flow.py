"""Village flow: Upgrade/Economy agent -> solver -> Chief Reviewer.  Owner: M4 (P4).

RULE-BASED STAND-IN (no LLM) so the Village Room works end to end now.
M4 can let Gemini choose priorities / explain the plan, but MUST keep:
  - the solver decides the times (agents never invent dates or durations)
  - the Chief approves only if engine.upgrade_solver.verify() finds no broken rule
  - every event cites evidence (profile / solver)
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from engine.upgrade_solver import HORIZON_HOURS, Task, solve, verify
from shared.schemas import AgentEvent, Evidence, PlayerProfile

CATALOG = json.loads((Path(__file__).resolve().parents[1] / "data" / "upgrade_catalog.json").read_text())
MAX_LAB_TASKS = 6
KEY_DEFENSES = ["eagle_artillery", "inferno_tower", "scattershot", "x_bow", "air_defense", "wizard_tower"]


def _utc(dt: datetime) -> datetime:
    """Times without a timezone are treated as UTC (same as war days)."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def hours_until(when: datetime, now: datetime) -> int:
    return max(0, int((when - now).total_seconds() // 3600))


def war_windows(war_days: list[str], now: datetime, horizon: int) -> list[tuple[int, int]]:
    """Each war day (UTC date) blocks 24 hours. Windows are clipped to the planning horizon."""
    out = []
    for d in sorted(set(war_days)):
        start = datetime.combine(date.fromisoformat(d), datetime.min.time(), tzinfo=timezone.utc)
        s, e = int((start - now).total_seconds() // 3600), int((start + timedelta(days=1) - now).total_seconds() // 3600)
        s, e = max(0, s), min(horizon, e)
        if s < e:
            out.append((s, e))
    return out


def candidate_tasks(p: PlayerProfile) -> list[Task]:
    pr = CATALOG["priority"]
    tasks = [Task(id=f"hero_{h}", label=f"{h.replace('_', ' ').title()} → level {lvl + 1}", resource="builder",
                  hours=CATALOG["hero_hours"].get(h, 72), priority=pr["hero"], hero=True)
             for h, lvl in sorted(p.heroes.items()) if h not in p.heroes_upgrading]
    tasks += [Task(id=f"def_{d}", label=f"{d.replace('_', ' ').title()} → next level", resource="builder",
                   hours=CATALOG["defense_hours"][d], priority=pr["defense"].get(d, pr["defense"]["default"]))
              for d in KEY_DEFENSES]
    lab = sorted(p.troops, key=lambda t: -pr["lab"].get(t, pr["lab"]["default"]))[:MAX_LAB_TASKS]
    tasks += [Task(id=f"lab_{t}", label=f"{t.replace('_', ' ').title()} → level {p.troops[t] + 1}", resource="lab",
                   hours=CATALOG["lab_hours_default"], priority=pr["lab"].get(t, pr["lab"]["default"]))
              for t in lab]
    return tasks


def plan_village(p: PlayerProfile, now: datetime) -> dict:
    now = _utc(now).replace(minute=0, second=0, microsecond=0)
    builders = p.builders_free
    lab_free_at = hours_until(_utc(datetime.fromisoformat(p.lab_busy_until)), now) if p.lab_busy_until else 0
    wars = war_windows(p.war_days, now, HORIZON_HOURS)
    tasks = candidate_tasks(p)
    events = [AgentEvent(
        agent="economy", type="propose",
        text=f"{len(tasks)} candidate upgrades for TH{p.town_hall}: {builders} free builder(s), "
             f"lab free in {lab_free_at}h, {len(wars)} war day(s) locked for heroes"
             + (f", already upgrading: {', '.join(p.heroes_upgrading)}" if p.heroes_upgrading else "") + ".",
        evidence=[Evidence(source="profile", ref=f"profile:{p.tag}"),
                  Evidence(source="api", ref=f"profile:{p.tag}.heroes")])]

    result = solve(tasks, builders, lab_free_at, wars)
    moved = [s for s in result["schedule"] if s["moved_for_war"]]
    events.append(AgentEvent(
        agent="economy", type="info",
        text=f"Solver ({result['status']}) scheduled {len(result['schedule'])} upgrades, "
             f"{len(result['unscheduled'])} left for later."
             + "".join(f" {s['label']} pushed to hour {s['start_hour']} (after war days)." for s in moved),
        evidence=[Evidence(source="solver", ref="schedule")]
        + [Evidence(source="solver", ref=f"schedule.{s['id']}.moved_for_war") for s in moved]))

    problems = verify(result["schedule"], builders, lab_free_at, wars)
    if problems:
        events.append(AgentEvent(agent="chief", type="reject",
                                 text="Rejected: " + "; ".join(problems[:3]),
                                 evidence=[Evidence(source="solver", ref="verify")]))
    else:
        events.append(AgentEvent(agent="chief", type="approve",
                                 text="✓ Verified: no hero upgrades on war days, builder and lab limits respected.",
                                 evidence=[Evidence(source="solver", ref="verify")]))
    return {"start": now.isoformat(), "builders": builders, "lab_free_at": lab_free_at,
            "war_windows": wars, "verified": not problems, **result,
            "events": [e.model_dump(mode="json") for e in events]}
