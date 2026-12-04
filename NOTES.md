# WarMind: Project Notes

Running notes for reviews and the team. **Update the log at the bottom after every work session.**
Last updated: 2026-12-04 (before first review)

---

## 1. The project in 30 seconds

**WarMind is an AI war room for Clash of Clans.** You upload a screenshot of an enemy base; WarMind
*sees* the base, a team of AI agents *plans* an attack and argues about it, and a game engine
*checks* every claim before it reaches you. A second room plans village upgrades around war days.

> Other AI tools guess. WarMind sees the base with its own trained model, plans with AI agents,
> and checks every move with a game engine.

**Problem (PS-AI-03):** one chatbot can't handle both halves of the game safely. It invents troop paths,
forgets your troop levels, and suggests upgrading a hero right before Clan War League.

**Our answer: three layers, each doing what it's good at**
| Layer | Does | Built with |
|---|---|---|
| **Seeing** | screenshot → base layout on the 44×44 grid | YOLO detector (training) + Gemini vision (working fallback) |
| **Reasoning** | agents propose, criticise, decide | Scout, Tactician, Critic, Chief, Economy agents |
| **Checking** | every number comes from a tool, never from the AI | simulator (heatmap, A* paths, damage), OR-Tools solver |

**Key design rule:** agents never make up numbers. Every claim carries evidence
(`{source, ref}`, e.g. `simulator: est_damage_taken.balloon`) and the UI shows it.

---

## 2. What works today (all on GitHub, all tested)

| Feature | Status | Proof |
|---|---|---|
| **Battle Room**: base → simulator → agents → verified attack plan | ✅ end to end | live stream of agent messages, every one with evidence |
| **Reject/fix loop**: Critic rejects with numbers, Tactician fixes | ✅ | demo_04 story below |
| **Village Room**: upgrade schedule with war days locked | ✅ | OR-Tools CP-SAT, optimal in 0.16 s |
| **Screenshot → base** (`/api/upload/base`) | ✅ with Gemini as stand-in detector | tested on a real TH5 screenshot |
| **Builder screenshot → upgrade timers** | ✅ | Gemini vision read all timers correctly in a test image |
| **Player profile** (CoC API → SQLite) + edit form | ✅ built | needs our CoC key for real data |
| **Evaluation page data** (`/api/eval`) | ✅ | all numbers measured live, none typed in |
| **Replay mode** (demo safety net) | ✅ | replays the last saved agent run |
| **Security hardening** | ✅ | 12 attack types blocked, each with a test |
| **LLM agents** (LangGraph + Gemini) | ✅ live | Battle: Tactician/Critic/Chief. Village: Economy agent focuses upgrades on the player's goal, Chief explains. Numbers only from the simulator/solver |
| **Automated tests** | ✅ **51 passing** | `python -m tests.test_backend` |

---

## 3. Demo stories (real outputs, not mock-ups)

### Battle Room on a real enemy base (`demo_04`)
A real TH5 enemy screenshot was scanned, fixed in the editor, then:
1. **Tactician:** Giants + Wizards + Wall Breakers *from the west*. It simulated all 4 sides and picked the best (108% HP lost).
2. **Critic: ❌ Rejected.** Giants expected to lose 108% HP; the path triggers Clan Castle troops.
3. **Tactician:** Mass Balloons *from the west* (69%; north 73%, south 87%, east 114%).
4. **Critic: ✅** 69% HP lost, acceptable. **Chief: ✓ Verified: Mass Balloons from the west.**

This matches real TH5 strategy (only one air defense → attack by air), and the engine arrived at it
from numbers, not from us telling it.

### Village Room
2 free builders, Grand Warden already upgrading, war on Dec 5–6:
> Archer Queen → level 76 **pushed to hour 144 (after war days)** · Chief: ✓ Verified

The Chief **re-checks the solver's schedule independently** (heroes on war days? too many builders?
two lab jobs at once?) before approving, so even a solver bug can't slip through.

---

## 4. Architecture

```
Screenshot ──► [Seeing] YOLO (soon) / Gemini vision ─► grid mapper ─► BaseLayout (44×44)
Builder screenshot ─► Gemini vision ─► suggested profile edit (player confirms)
Player tag ─► CoC API (proxy) ─► Player Profile (SQLite)

[Checking]  heatmap · trap map · Clan Castle range · A* troop paths · damage model · OR-Tools solver
   ▲ tools
[Reasoning] Battle:  Scout → Tactician ⇄ Critic (max 3 rounds) → Chief
            Village: Economy agent → solver → Chief Reviewer
   │ WebSocket (live messages)
FastAPI ─► Next.js dashboard (in progress) · Langfuse tracing · /api/eval
```

**Tech:** Python, FastAPI, WebSockets, SQLite, Pydantic, NumPy/OpenCV, OR-Tools, Gemini
(`gemini-3.5-flash`, backup `gemini-3.1-flash-lite`), Ultralytics YOLO, Langfuse, Next.js + Konva.

---

## 5. Engineering decisions worth explaining

| Decision | Why |
|---|---|
| **Gemini vision as a stand-in detector** | The YOLO model takes hours to train; Gemini lets the full pipeline work today. YOLO replaces it with no other change (`perception/yolo_detector.py`). |
| **Walls read from pixel colours, not AI** | Gemini drew walls badly. Grass is green and walls aren't, so we project every grid tile onto the screenshot and read its colour. Deterministic and free. |
| **Grid mapping without clicking corners** | Tile size is estimated from the buildings themselves (a size-3 building is ~3 tiles wide). **100% exact placement** when fed correct boxes. |
| **Building-count sanity check** | The AI miscounts (it once reported 2 air defenses at TH5, which allows 1). The server flags impossible counts for the editor instead of trusting the model. |
| **Chief verifies independently** | Agents and solvers can be wrong; the final check is plain code. |
| **Upload results are suggestions** | Screenshot readings pre-fill a form; the player confirms. A misread or booby-trapped image can't change data by itself. |

### Bugs we found in our own engine and fixed (shows rigour)
1. **Defenses never died.** The first simulator assumed every defense fires all battle long, which unfairly
   punished slow troops like balloons (449% HP lost). Now destroyed defenses stop shooting.
2. **Every army was 10 troops.** 10 P.E.K.K.As is impossible. Army size now = camp space ÷ housing
   (27 balloons at TH5). This is what turned the TH5 verdict from "giants" to "balloons".
3. **Fixed attack side.** The Tactician now tests all 4 sides in the simulator and picks the best.
4. **Impossible troops.** It suggested Hog Riders at TH5 (they unlock at TH7). It now only uses troops the Town Hall has.

---

## 6. Security: built like an ethical hacker would attack it

Every item below has an automated test that **actually performs the attack** and checks it fails.

| Attack | Defence |
|---|---|
| Path traversal (`..\..\.env` in a base id) | strict id format + path re-check |
| Cross-site WebSocket hijacking (CORS doesn't protect WebSockets) | Origin header check |
| XSS through agent text / player names | text rendered with `textContent`; strict security headers |
| SQL injection via player tag | tag must match the CoC alphabet; parameterised queries |
| Mass assignment (`town_hall: 99` in the edit form) | only 4 editable fields accepted |
| Crashing the engine with off-grid walls | every tile checked against 44×44 |
| Overload (1000 troops, 10k buildings, huge bodies) | size caps, 1 MB / 8 MB limits, per-IP rate limits |
| Fake images / decompression bombs (tiny file claiming 50000×50000 px) | real type from file bytes, size read from header *before* decoding |
| Hidden payloads / GPS data in images | every image re-encoded |
| **Prompt injection** ("ignore all rules" written in a screenshot) | untrusted data fenced off in prompts. **Tested live: Gemini ignored it.** |
| Malicious AI output (`<script>`, absurd timers) | every AI answer validated and cleaned |
| Leaked secrets | keys only in `.env` (git-ignored), never in URLs or logs |

---

## 7. Measured numbers (from `/api/eval` and our test runs)

| Metric | Value | Notes |
|---|---|---|
| Agent claims backed by evidence | **100%** (12/12 live) | the core promise |
| Grid placement accuracy (mapping maths) | **100% exact** on 4 demo bases | with correct boxes; detector errors come on top |
| Upgrade solver | optimal in **0.16 s** | OR-Tools CP-SAT |
| Battle agents | ~21 s with Gemini (5 calls, streamed live) · ~0.4 s rule-based | measured on demo_04 |
| Gemini call | ~6–10 s | builder screenshot end to end: 9.5 s |
| Base screenshot scan (Gemini) | ~31–35 s | YOLO will be far faster |
| Detector mAP | *not trained yet* | P2 training now; the page says so honestly |
| Automated tests | **51 passing** | features + attacks + LLM agent guards |

---

## 8. Honest limitations (say these before the reviewer finds them)

1. **The LLM's advice is words, and words can be wrong.** It can't invent numbers (code removes them),
   approve a plan the engine rejects, or name a spell the Town Hall can't brew (code drops that step), but
   tactics advice is still advice. Free-tier Gemini hits rate limits (429); the backup model takes over,
   then rule-based agents. Leave about a minute between live battles in the demo.
2. **Gemini mislabels some buildings** (about 3–4 of 38 per scan, and it varies run to run). The count check flags them; YOLO is the real fix.
3. **Walls come out with gaps**, so wall compartments rarely close on scanned bases. Editor fix for now; a YOLO wall class later.
4. **Game numbers are not yet checked against the wiki** (`verified: false`). The wiki blocks automated reading,
   so the check is manual: [data/STATS_CHECKLIST.md](data/STATS_CHECKLIST.md) (TH5 first). The engine aims to be
   *consistent and explainable*, not exact.
5. **The frontend is in progress.** Today's visuals come from a developer test page (`/viewer`).
6. **Player profiles need our CoC API key** (pending); tested with a fake player so far.

---

## 9. Likely reviewer questions

**"Is it really an LLM, or just if/else?"** Both, on purpose. Gemini agents (LangGraph graph:
Scout → Tactician ⇄ Critic → Chief) **choose and explain**; the simulator **computes**; plain code **verifies**.
If the Critic model approves a plan the simulator says is too costly, an *engine guard* overrides it and
says so in the chat. Any digit the model writes is deleted, so every number on screen came from a tool.

**"Why not just ask ChatGPT?"** A chatbot invents numbers. In WarMind every number comes from a tool,
shows its source, and is checked by code. We measure that: 100% of claims carry evidence.

**"Where is the ML / your own model?"** A YOLO building detector trained on Roboflow data + our own
screenshots. The pipeline, class list, pre-labelling tool and hook-up are done; training is under way.
The mAP goes on the evaluation page when measured, never before.

**"How accurate is the simulator?"** It's a simplified model, aiming to be consistent and explainable.
We found and fixed 4 modelling flaws ourselves (section 5), and its TH5 verdict matches real strategy.

**"What if Gemini is slow or down?"** Retry, then a backup model, then replay mode; the scan falls back
to the base editor. Nothing crashes: errors give a clear message.

**"Is it secure?"** Section 6. Every attack listed is a live automated test.

---

## 10. Team & what's next

| Who | Owns | Next |
|---|---|---|
| Leader | integration, game data, demo, pitch, CoC API | CoC key; [stats checklist](data/STATS_CHECKLIST.md) (or hand to P3); demo script |
| P2 (ML) | detector + grid mapping | train YOLO ([ml/README.md](ml/README.md)) → `best.pt` + `metrics.json` |
| P3 (engine) | simulator + solver | tune with verified stats |
| P4 (agents/backend) | LLM agents | Battle + Village agents done; next: help P5 wire the WebSocket and Village goal box |
| P5 (frontend) | dashboard | Battle Room, Village Room, editor, evaluation page ([frontend/README.md](frontend/README.md)) |

**Plan phases:** Phase 0 (kickoff) ✅ except CoC key · Backend for phases 1–3 ✅ ·
Next: frontend, trained detector, stats checklist, CoC key → then Phase 4 polish (Docker optional).

---

## 11. Log (add a line after each session)

| Date | What changed |
|---|---|
| 2026-12-04 | Repo + skeleton; shared data formats; 3 demo bases; simulator + rule-based agents; dev viewer |
| 2026-12-04 | Backend: player profile, base editor save, replay; security hardening (12 attacks) |
| 2026-12-04 | Village Room: OR-Tools scheduler with war-day lock + independent Chief verification |
| 2026-12-04 | Gemini key working; shared Gemini helper; builder screenshot reading (prompt-injection tested) |
| 2026-12-04 | Screenshot → base scan; TH5 support; real enemy base `demo_04`; simulator fixes (defenses die, army size, best side) |
| 2026-12-04 | `/api/eval`, YOLO hook-up, Gemini pre-labelling for training, Langfuse tracing; 42 tests |
| 2026-12-04 | **P4: LLM battle agents** (LangGraph + Gemini) with engine guard, digit filter, step-by-step rule fallback; Langfuse spans per agent + guardrail events; 47 tests |
| 2026-12-04 | Langfuse live (US region); startup warm-up (first battle 15.8 s → 2 s); spell list + Chief spell check; **Village Economy agent** (goal → focus, Chief explains); stats checklist; 51 tests |
