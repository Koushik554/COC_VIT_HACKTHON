"""Battle flow: Scout -> Tactician <-> Critic (max 3 rounds) -> Chief.  Owner: M4.

THIS IS A RULE-BASED STAND-IN with no LLM, so the whole pipeline runs from hour 1.
M4 replaces the bodies with a LangGraph + Gemini graph but MUST keep:
  - the generator signature: run_battle(layout) -> yields AgentEvent
  - every number in `text` comes from a tool result and is cited in `evidence`
  - MAX_ROUNDS, after which the Chief decides
"""
from __future__ import annotations

import os
from typing import Iterator

from engine.simulator import simulate, troops_available
from shared.schemas import AgentEvent, BaseLayout, Evidence

MAX_ROUNDS = 3
DAMAGE_LIMIT = 1.0  # Critic rejects a plan if the group is expected to lose >100% HP

# Candidate armies the Tactician tries in order: (troops, label).
# Only armies whose troops exist at the base's Town Hall are tried (no Hog Riders at TH5).
CANDIDATES = [
    (["hog_rider"], "Hog Riders"),
    (["giant", "wizard", "wall_breaker"], "Giants + Wizards + Wall Breakers"),
    (["pekka", "wall_breaker"], "P.E.K.K.A + Wall Breakers"),
    (["balloon"], "Mass Balloons"),
    (["dragon", "balloon"], "Dragons + Balloons"),
]
SIDES = {"west": (2, 22), "east": (41, 22), "north": (22, 2), "south": (22, 41)}


def best_side(layout: BaseLayout, troops: list[str]):
    """The Tactician tests every entry side in the simulator and keeps the cheapest one."""
    main = troops[0]
    results = {side: simulate(layout, troops, drop) for side, drop in SIDES.items()}
    side = min(results, key=lambda k: results[k].est_damage_taken[main])
    return side, results[side], {k: r.est_damage_taken[main] for k, r in results.items()}


def candidates_for(th: int) -> list:
    ok = troops_available(th)
    return [c for c in CANDIDATES if set(c[0]) <= ok]


def run_battle(layout: BaseLayout) -> Iterator[AgentEvent]:
    """LLM agents (LangGraph + Gemini) when a Gemini key is configured, else the rule-based agents.
    Both obey the same evidence rule; the LLM flow also falls back to rules step by step on an outage."""
    if os.environ.get("GEMINI_API_KEY") and os.environ.get("WARMIND_AGENTS", "llm") == "llm":
        from agents.battle_graph import run_battle_llm
        return run_battle_llm(layout)
    return run_battle_rules(layout)


def run_battle_rules(layout: BaseLayout) -> Iterator[AgentEvent]:
    defs = layout.buildings
    yield AgentEvent(agent="scout", type="info",
                     text=f"Town Hall {layout.town_hall}, {len(defs)} buildings, "
                          f"{len(layout.compartments)} wall compartments.",
                     evidence=[Evidence(source="detector", ref=f"base:{layout.base_id}")])

    options = candidates_for(layout.town_hall)
    tried = []  # (damage, label, main troop)
    for rnd in range(1, min(MAX_ROUNDS, len(options)) + 1):
        troops, army = options[rnd - 1]
        main = troops[0]
        side, sim, by_side = best_side(layout, troops)
        label = f"{army} from the {side}"
        others = ", ".join(f"{k} {v:.0%}" for k, v in sorted(by_side.items(), key=lambda kv: kv[1]) if k != side)
        yield AgentEvent(agent="tactician", type="propose", round=rnd,
                         text=f"Plan {rnd}: {label}, drop at tile {list(SIDES[side])}. "
                              f"Best of 4 sides: {main} loses {by_side[side]:.0%} HP here (others: {others}).",
                         evidence=[Evidence(source="simulator", ref=f"paths.{main}"),
                                   Evidence(source="simulator", ref=f"est_damage_taken.{main}")])

        dmg = sim.est_damage_taken[main]
        tried.append((dmg, label, main))
        if dmg > DAMAGE_LIMIT:
            refs = [Evidence(source="simulator", ref=f"est_damage_taken.{main}")]
            refs += [Evidence(source="simulator", ref=f"warnings.{w.id}") for w in sim.warnings[:2]]
            top = "; ".join(w.text for w in sim.warnings[:2])
            yield AgentEvent(agent="critic", type="reject", round=rnd,
                             text=f"Rejected: {main} expected to lose {dmg:.0%} HP. {top}.",
                             evidence=refs)
            continue

        yield AgentEvent(agent="critic", type="approve", round=rnd,
                         text=f"{main} expected to lose {dmg:.0%} HP, {len(sim.warnings)} warnings. Acceptable.",
                         evidence=[Evidence(source="simulator", ref=f"est_damage_taken.{main}")])
        yield AgentEvent(agent="chief", type="approve", round=rnd,
                         text=f"✓ Verified plan: {label}.",
                         evidence=[Evidence(source="simulator", ref=f"est_damage_taken.{main}")])
        return

    dmg, label, main = min(tried)
    yield AgentEvent(agent="chief", type="approve", round=MAX_ROUNDS,
                     text=f"No plan passed the Critic in {len(tried)} rounds. Choosing the least-damage plan "
                          f"({label}, {dmg:.0%} HP lost). Risk flagged.",
                     evidence=[Evidence(source="simulator", ref=f"est_damage_taken.{main}")])
