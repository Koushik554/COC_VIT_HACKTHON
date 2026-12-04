"""Battle Room with real LLM agents (LangGraph + Gemini).  Owner: M4 (P4).

    scout (tools only) → tactician (LLM picks army, simulator computes) → critic (LLM judges, engine guards)
        → [reject & rounds left] → tactician ...   → [approve or out of rounds] → chief (LLM advice, code verifies)

Rules that make this safe to trust:
1. The LLM never produces a number. It chooses (which army, approve/reject) and explains in words;
   every number in a message comes from the simulator via a template, and any digit the LLM writes
   is removed (words_only).
2. The engine guards the LLM: if the Critic model approves a plan the simulator says is too costly,
   the guard overrides it to a rejection, and says so in the message.
3. Every LLM step has a rule-based fallback, so a Gemini outage degrades the reasoning, never the demo.
4. Max 3 rounds, then the Chief decides.
"""
from __future__ import annotations

import json
import math
import operator
import re
from collections import Counter
from typing import Annotated, Iterator, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from agents.battle_flow import CANDIDATES, DAMAGE_LIMIT, MAX_ROUNDS, SIDES, best_side, candidates_for
from backend.llm import LLMUnavailable, generate_json, untrusted, words_only
from backend.tracing import observe, update
from engine.simulator import STATS, _hits, cc_range, defenses, spells_available, stats_for
from shared.schemas import AgentEvent, BaseLayout, Evidence

ARMY_LABEL = {"+".join(t): label for t, label in CANDIDATES}
FALLBACK_NOTE = " (rule-based: AI unavailable)"


# ---------------- helpers ----------------
def scout_facts(layout: BaseLayout) -> dict:
    defs = stats_for(layout.town_hall)[0]
    shooters = defenses(layout)
    centers = [(b.x + b.size / 2, b.y + b.size / 2) for b in layout.buildings]
    mid = (sum(c[0] for c in centers) / len(centers), sum(c[1] for c in centers) / len(centers))
    cc = cc_range(layout)
    return {
        "town_hall": layout.town_hall,
        "defenses": dict(Counter(b.type for b in shooters)),
        "dps_vs_air": round(sum(defs[b.type]["dps"] for b in shooters if _hits(b, True))),
        "dps_vs_ground": round(sum(defs[b.type]["dps"] for b in shooters if _hits(b, False))),
        "wall_compartments": len(layout.compartments),
        "clan_castle_central": bool(cc and math.dist(cc.center, mid) <= 6),
        "armies_available": ["+".join(t) for t, _ in candidates_for(layout.town_hall)],
        "spells_available": spells_available(layout.town_hall),
    }


class State(TypedDict):
    layout: BaseLayout
    facts: dict
    tried: list  # [{army, side, damage, by_side, warnings, verdict, reason}]
    round: int
    llm_ok: bool  # False after the first outage: later steps go rule-based at once
    events: Annotated[list, operator.add]


class _TacticianOut(BaseModel):
    army: str
    why: str


class _CriticOut(BaseModel):
    verdict: str  # approve | reject
    why: str


class _ChiefOut(BaseModel):
    steps: list[str]


ALL_SPELLS = [n for n in STATS.get("spells", {}) if not n.startswith("_")]


def _bad_spell(step: str, facts: dict) -> bool:
    """Code check on the model's advice: drop a step that names a spell this Town Hall can't brew.
    Only counts when the step talks about spells ("hogs jump the walls" is not a Jump Spell)."""
    low = step.lower()
    if "spell" not in low:
        return False
    return any(re.search(rf"\b{sp}\b", low) and sp not in facts["spells_available"] for sp in ALL_SPELLS)


def _history(tried: list) -> str:
    return json.dumps([{k: t[k] for k in ("army", "side", "damage", "verdict", "reason")} for t in tried])


# ---------------- nodes ----------------
def scout(state: State) -> dict:
    f = state["facts"]
    d = ", ".join(f"{n} {t.replace('_', ' ')}" for t, n in sorted(f["defenses"].items()))
    text = (f"Town Hall {f['town_hall']}: {d}. Defense damage vs air {f['dps_vs_air']}/s, vs ground "
            f"{f['dps_vs_ground']}/s. {f['wall_compartments']} wall compartments; Clan Castle "
            f"{'near the centre' if f['clan_castle_central'] else 'off-centre'}.")
    ev = AgentEvent(agent="scout", type="info", text=text,
                    evidence=[Evidence(source="detector", ref=f"base:{state['layout'].base_id}"),
                              Evidence(source="simulator", ref="heatmap")])
    return {"events": [ev]}


def tactician(state: State) -> dict:
    layout, tried, rnd = state["layout"], state["tried"], state["round"] + 1
    untried = [a for a in state["facts"]["armies_available"] if a not in {t["army"] for t in tried}]
    army, why, note, llm_ok = untried[0], "", "", state["llm_ok"]
    try:
        if not llm_ok:
            raise LLMUnavailable("skipped")
        out = generate_json(
            "You are the Tactician in a Clash of Clans war room. Choose ONE army for the next attack plan "
            "from the allowed list, learning from earlier rejected plans. Reply with army (exactly one id "
            "from the allowed list) and why: one or two short sentences in words, no numbers.",
            _TacticianOut, purpose="tactician",
            parts=[untrusted("base_facts", json.dumps(state["facts"])),
                   untrusted("allowed_armies", json.dumps(untried)),
                   untrusted("earlier_plans", _history(tried))])
        if out.army in untried:
            army, why = out.army, words_only(out.why)
    except LLMUnavailable:
        note, llm_ok = FALLBACK_NOTE, False
    troops = army.split("+")
    main = troops[0]
    side, sim, by_side = best_side(layout, troops)
    others = ", ".join(f"{k} {v:.0%}" for k, v in sorted(by_side.items(), key=lambda kv: kv[1]) if k != side)
    text = (f"Plan {rnd}: {ARMY_LABEL[army]} from the {side}, drop at tile {list(SIDES[side])}. Best of 4 sides: "
            f"{main} loses {by_side[side]:.0%} HP here (others: {others}).")
    text += (f" Why: {why}" if why else "") + note
    ev = AgentEvent(agent="tactician", type="propose", round=rnd, text=text,
                    evidence=[Evidence(source="simulator", ref=f"paths.{main}"),
                              Evidence(source="simulator", ref=f"est_damage_taken.{main}")])
    record = {"army": army, "side": side, "damage": sim.est_damage_taken[main], "by_side": by_side,
              "warnings": [w.text for w in sim.warnings][:6], "warning_ids": [w.id for w in sim.warnings][:6],
              "verdict": None, "reason": ""}
    return {"events": [ev], "tried": tried + [record], "round": rnd, "llm_ok": llm_ok}


def critic(state: State) -> dict:
    tried = [dict(t) for t in state["tried"]]
    last, rnd = tried[-1], state["round"]
    main = last["army"].split("+")[0]
    within_limit = last["damage"] <= DAMAGE_LIMIT
    verdict, why, note, llm_ok = ("approve" if within_limit else "reject"), "", "", state["llm_ok"]
    try:
        if not llm_ok:
            raise LLMUnavailable("skipped")
        out = generate_json(
            "You are the Critic in a Clash of Clans war room. Judge the proposed attack using ONLY the "
            "simulator results given. Reject if the army is likely to fail (loss close to or above the limit) "
            "or a warning cannot be handled. Triggering Clan Castle troops alone is NOT a reason to reject: "
            "the Chief plans a lure for that. "
            "Reply verdict (approve or reject) and why: one or two short sentences in words, no numbers.",
            _CriticOut, purpose="critic",
            parts=[untrusted("plan", json.dumps({k: last[k] for k in ("army", "side", "warnings")})),
                   untrusted("simulator", json.dumps({"fraction_of_army_hp_lost": last["damage"],
                                                      "limit": DAMAGE_LIMIT,
                                                      "fraction_lost_by_side": last["by_side"]}))])
        llm_verdict = out.verdict.strip().lower()
        why = words_only(out.why)
        if llm_verdict == "approve" and not within_limit:
            with observe("engine_guard", as_type="guardrail",
                         input={"model_verdict": "approve", "damage": last["damage"], "limit": DAMAGE_LIMIT},
                         output={"verdict": "reject"}):
                pass  # shows up in Langfuse as a guardrail event: the code overruled the model
            verdict, why = "reject", ("Engine guard: the Critic model approved, but the simulator puts the loss "
                                      "above the limit, so the plan is rejected.")
        elif llm_verdict in ("approve", "reject"):
            verdict = llm_verdict  # the model may be stricter than the limit, never looser
    except LLMUnavailable:
        note, llm_ok = FALLBACK_NOTE, False
    last["verdict"], last["reason"] = verdict, why
    refs = [Evidence(source="simulator", ref=f"est_damage_taken.{main}")]
    refs += [Evidence(source="simulator", ref=f"warnings.{w}") for w in last["warning_ids"][:2]]
    if verdict == "reject":
        top = "; ".join(last["warnings"][:2])
        text = f"Rejected: {main} expected to lose {last['damage']:.0%} HP." + (f" {top}." if top else "")
    else:
        text = f"{main} expected to lose {last['damage']:.0%} HP, {len(last['warnings'])} warnings. Acceptable."
    text += (f" Critic: {why}" if why else "") + note
    ev = AgentEvent(agent="critic", type=verdict, round=rnd, text=text, evidence=refs)
    return {"events": [ev], "tried": tried, "llm_ok": llm_ok}


def after_critic(state: State) -> str:
    last = state["tried"][-1]
    untried = [a for a in state["facts"]["armies_available"] if a not in {t["army"] for t in state["tried"]}]
    if last["verdict"] == "approve" or state["round"] >= MAX_ROUNDS or not untried:
        return "chief"
    return "tactician"


def chief(state: State) -> dict:
    tried = state["tried"]
    approved = [t for t in tried if t["verdict"] == "approve"]
    plan = approved[-1] if approved else min(tried, key=lambda t: t["damage"])
    main = plan["army"].split("+")[0]
    label = f"{ARMY_LABEL[plan['army']]} from the {plan['side']}"
    verified = plan["damage"] <= DAMAGE_LIMIT and plan["verdict"] == "approve"  # code re-check, not the model
    steps, note = [], ""
    try:
        if not state["llm_ok"]:
            raise LLMUnavailable("skipped")
        out = generate_json(
            "You are the Chief of a Clash of Clans war room. Give the player three or four short deployment "
            "steps for the chosen plan, using the warnings (for example how to deal with Clan Castle troops). "
            "Only mention spells from spells_available and troops in the plan's army; if no spells are "
            "available, use troops only. Words only, no numbers.",
            _ChiefOut, purpose="chief",
            parts=[untrusted("plan", json.dumps({"army": plan["army"], "side": plan["side"],
                                                 "warnings": plan["warnings"]})),
                   untrusted("base_facts", json.dumps(state["facts"]))])
        steps = [s for s in (words_only(x, 160) for x in out.steps[:4]) if s and not _bad_spell(s, state["facts"])]
    except LLMUnavailable:
        note = FALLBACK_NOTE
    how = (" How to attack: " + " ".join(f"{i}) {s}" for i, s in enumerate(steps, 1))) if steps else ""
    if verified:
        text = f"✓ Verified plan: {label}.{how}"
    else:
        text = (f"No plan passed the Critic in {len(tried)} rounds. Choosing the least-damage plan "
                f"({label}, {plan['damage']:.0%} HP lost). Risk flagged.{how}")
    ev = AgentEvent(agent="chief", type="approve", round=state["round"], text=text + note,
                    evidence=[Evidence(source="simulator", ref=f"est_damage_taken.{main}")])
    return {"events": [ev]}


def _traced(name, fn):
    """Each graph step becomes its own Langfuse span (with its Gemini calls nested inside),
    so a trace reads Scout → Tactician → Critic → ... → Chief. A no-op when tracing is off."""
    def node(state: State) -> dict:
        with observe(f"agent:{name}", as_type="agent", input={"round": state["round"]}) as obs:
            out = fn(state)
            update(obs, output=[e.model_dump(mode="json") for e in out.get("events", [])],
                   metadata={"llm_ok": out.get("llm_ok", state["llm_ok"])})
            return out
    return node


def _build():
    g = StateGraph(State)
    for name, fn in (("scout", scout), ("tactician", tactician), ("critic", critic), ("chief", chief)):
        g.add_node(name, _traced(name, fn))
    g.add_edge(START, "scout")
    g.add_edge("scout", "tactician")
    g.add_edge("tactician", "critic")
    g.add_conditional_edges("critic", after_critic, {"tactician": "tactician", "chief": "chief"})
    g.add_edge("chief", END)
    return g.compile()


GRAPH = _build()


def run_battle_llm(layout: BaseLayout) -> Iterator[AgentEvent]:
    state: State = {"layout": layout, "facts": scout_facts(layout), "tried": [], "round": 0,
                    "llm_ok": True, "events": []}
    for update in GRAPH.stream(state, stream_mode="updates"):
        for node_update in update.values():
            yield from node_update.get("events", [])

