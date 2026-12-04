"""Village flow: Economy agent -> solver -> Chief Reviewer.  Owner: M4 (P4).

With a Gemini key (backend.llm.agents_use_llm):
  - Economy agent (Gemini) reads the player's goal and picks up to MAX_FOCUS upgrades to focus on.
    Code checks every id against the candidate list and raises their priority by FOCUS_BOOST.
  - Chief (Gemini) explains the finished schedule in words.
Without a key, or after a Gemini outage: the same flow with fixed priorities and no explanation.
Rules that never change:
  - the solver decides the times (agents never invent dates or durations; digits in model text are removed)
  - the Chief approves only if engine.upgrade_solver.verify() finds no broken rule
  - every event cites evidence (profile / solver)
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from pydantic import BaseModel

from backend.llm import LLMUnavailable, agents_use_llm, generate_json, untrusted, words_only
from engine.upgrade_solver import HORIZON_HOURS, Task, solve, verify
from shared.schemas import AgentEvent, Evidence, PlayerProfile

CATALOG = json.loads((Path(__file__).resolve().parents[1] / "data" / "upgrade_catalog.json").read_text())
MAX_LAB_TASKS = 6
KEY_DEFENSES = ["eagle_artillery", "inferno_tower", "scattershot", "x_bow", "air_defense", "wizard_tower"]
MAX_FOCUS = 4
FOCUS_BOOST = 3
FALLBACK_NOTE = " (rule-based: AI unavailable)"


class _EconomyOut(BaseModel):
    focus: list[str]
    why: str


class _ChiefOut(BaseModel):
    summary: str


def economy_focus(tasks: list[Task], p: PlayerProfile, goal: str | None) -> tuple[list[str], str]:
    """Gemini picks which upgrades serve the player's goal. Returns (valid task ids, reasoning in words)."""
    out = generate_json(
        "You are the Economy agent in a Clash of Clans war room. The player states a goal. Choose up to "
        "four upgrade ids from the candidate list that best serve that goal (heroes, defenses or lab). "
        "You do not choose times: a solver schedules them around war days. Reply focus (ids copied "
        "exactly from the candidate list) and why: one or two short sentences in words, no numbers.",
        _EconomyOut, purpose="economy",
        parts=[untrusted("player_goal", goal or "balanced progress, ready for war"),
               untrusted("player", json.dumps({"town_hall": p.town_hall, "heroes_upgrading": p.heroes_upgrading,
                                               "war_days": len(p.war_days)})),
               untrusted("candidates", json.dumps([{"id": t.id, "label": t.label, "resource": t.resource}
                                                    for t in tasks]))])
    ids = {t.id for t in tasks}
    focus = list(dict.fromkeys(f for f in out.focus if f in ids))[:MAX_FOCUS]
    return focus, words_only(out.why)


def chief_summary(result: dict, wars: list) -> str:
    """Gemini explains the verified schedule in words. It sees the solver output; it changes nothing."""
    out = generate_json(
        "You are the Chief of a Clash of Clans war room. Explain this verified upgrade plan to the player "
        "in two or three short sentences: what to start first and what waits until after war. "
        "Words only, no numbers, no dates.",
        _ChiefOut, purpose="village_chief",
        parts=[untrusted("schedule", json.dumps([{k: s[k] for k in ("label", "start_hour", "lane", "moved_for_war")}
                                                  for s in result["schedule"]])),
               untrusted("unscheduled", json.dumps(result["unscheduled"])),
               untrusted("war_windows", json.dumps(wars))])
    return words_only(out.summary, 400)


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


def plan_village(p: PlayerProfile, now: datetime, goal: str | None = None) -> dict:
    now = _utc(now).replace(minute=0, second=0, microsecond=0)
    builders = p.builders_free
    lab_free_at = hours_until(_utc(datetime.fromisoformat(p.lab_busy_until)), now) if p.lab_busy_until else 0
    wars = war_windows(p.war_days, now, HORIZON_HOURS)
    tasks = candidate_tasks(p)
    use_llm, focus, why, note = agents_use_llm(), [], "", ""
    if use_llm:
        try:
            focus, why = economy_focus(tasks, p, goal)
        except LLMUnavailable:
            use_llm, note = False, FALLBACK_NOTE
    tasks = [replace(t, priority=t.priority + FOCUS_BOOST) if t.id in focus else t for t in tasks]
    labels = {t.id: t.label for t in tasks}
    text = (f"{len(tasks)} candidate upgrades for TH{p.town_hall}: {builders} free builder(s), "
            f"lab free in {lab_free_at}h, {len(wars)} war day(s) locked for heroes"
            + (f", already upgrading: {', '.join(p.heroes_upgrading)}" if p.heroes_upgrading else "") + ".")
    if focus:
        text += f" Focus for your goal (priority raised): {', '.join(labels[f] for f in focus)}."
    text += (f" Why: {why}" if why else "") + note
    evidence = [Evidence(source="profile", ref=f"profile:{p.tag}"),
                Evidence(source="api", ref=f"profile:{p.tag}.heroes")]
    evidence += [Evidence(source="solver", ref=f"priority.{f}") for f in focus]
    events = [AgentEvent(agent="economy", type="propose", text=text, evidence=evidence)]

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
        summary = ""
        if use_llm:
            try:
                summary = chief_summary(result, wars)
            except LLMUnavailable:
                summary = ""
        events.append(AgentEvent(agent="chief", type="approve",
                                 text="✓ Verified: no hero upgrades on war days, builder and lab limits respected."
                                      + (f" {summary}" if summary else ""),
                                 evidence=[Evidence(source="solver", ref="verify")]))
    return {"start": now.isoformat(), "builders": builders, "lab_free_at": lab_free_at,
            "war_windows": wars, "verified": not problems, "focus": focus, **result,
            "events": [e.model_dump(mode="json") for e in events]}
