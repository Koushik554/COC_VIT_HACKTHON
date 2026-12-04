"""Battle flow: Scout -> Tactician <-> Critic (max 3 rounds) -> Chief.  Owner: M4.

THIS IS A RULE-BASED STAND-IN with no LLM, so the whole pipeline runs from hour 1.
M4 replaces the bodies with a LangGraph + Gemini graph but MUST keep:
  - the generator signature: run_battle(layout) -> yields AgentEvent
  - every number in `text` comes from a tool result and is cited in `evidence`
  - MAX_ROUNDS, after which the Chief decides
"""
from __future__ import annotations

from typing import Iterator

from engine.simulator import simulate
from shared.schemas import AgentEvent, BaseLayout, Evidence

MAX_ROUNDS = 3
DAMAGE_LIMIT = 1.0  # Critic rejects a plan if the group is expected to lose >100% HP

# Candidate armies the Tactician tries in order: (troops, drop tile, label)
CANDIDATES = [
    (["hog_rider"], (2, 22), "Hog Riders from the west"),
    (["pekka", "wall_breaker"], (22, 42), "P.E.K.K.A + Wall Breakers from the south"),
    (["dragon", "balloon"], (42, 22), "Dragons + Balloons from the east"),
]


def run_battle(layout: BaseLayout) -> Iterator[AgentEvent]:
    defs = layout.buildings
    yield AgentEvent(agent="scout", type="info",
                     text=f"Town Hall {layout.town_hall}, {len(defs)} buildings, "
                          f"{len(layout.compartments)} wall compartments.",
                     evidence=[Evidence(source="detector", ref=f"base:{layout.base_id}")])

    tried = []  # (damage, label, main troop)
    for rnd in range(1, MAX_ROUNDS + 1):
        troops, drop, label = CANDIDATES[(rnd - 1) % len(CANDIDATES)]
        sim = simulate(layout, troops, drop)
        main = troops[0]
        yield AgentEvent(agent="tactician", type="propose", round=rnd,
                         text=f"Plan {rnd}: {label}, drop at tile {list(drop)}.",
                         evidence=[Evidence(source="simulator", ref=f"paths.{main}")])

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
                     text=f"No plan passed the Critic in {MAX_ROUNDS} rounds. Choosing the least-damage plan "
                          f"({label}, {dmg:.0%} HP lost). Risk flagged.",
                     evidence=[Evidence(source="simulator", ref=f"est_damage_taken.{main}")])
