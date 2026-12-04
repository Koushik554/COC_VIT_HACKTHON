# WarMind: AI War Room

PS-AI-03 · Clash of Clans AI War Room · Domain: AI & ML

> Other AI tools guess. WarMind sees the base with its own trained model, plans with AI agents, and checks every move with a game engine.

**Project notes, status and review prep: [NOTES.md](NOTES.md)**

Three layers: **our trained model does the seeing** · **LLM agents do the reasoning** · **plain algorithms do the checking**.

## Team

| Person | Owns | Phase 1 task (hours 1–5) |
|---|---|---|
| **Leader** | Integration, M7 (game stats, demo bases, pitch), CoC API + player profile | Check `data/game_stats.json` against the wiki; CoC API → player profile |
| **P2 (ML)** | M1 detector + M2 grid mapping | Merge Roboflow datasets, train YOLO nano on Colab ([ml/README.md](ml/README.md)) |
| **P3 (Python)** | M3 engine + OR-Tools upgrade solver | Tune `engine/simulator.py`; start the Village Room solver |
| **P4 (LLM/agents)** | M4 agents + M5 backend | LLM battle agents in `agents/battle_graph.py` (LangGraph + Gemini); next: Village agent |
| **P5 (React)** | M6 dashboard | Next.js app drawing the base on a canvas ([frontend/README.md](frontend/README.md)) |

## Setup (every laptop)

**Use Python 3.12, 3.13 or 3.14, not 3.15** (some libraries don't support it yet).
If you have several versions on Windows, `py -0` lists them; create the venv with `py -3.14 -m venv .venv`.

```bash
git clone https://github.com/Koushik554/COC_VIT_HACKTHON.git && cd COC_VIT_HACKTHON
py -3.14 -m venv .venv            # or: python -m venv .venv  (if python is 3.12-3.14)
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # then fill in your own keys
uvicorn backend.main:app --port 8000
```

After changing Python code, **stop the server (Ctrl+C) and start it again**. `--reload` exists but hung twice on Windows in our tests.
Run the tests before you push: `python -m tests.test_backend` (all must pass).

**Every new terminal: activate the venv first** (`.venv\Scripts\activate`; you'll see `(.venv)` in the prompt).
Without it, `python` may be a different version that is missing packages.

Open **http://localhost:8000/viewer**, pick a base, click **Run Battle Room**. You should see the heatmap and a troop path, then the agents reject Hog Riders and verify P.E.K.K.A.

Check your keys: `python scripts/check_keys.py "#YOURTAG"`

### Langfuse tracing (optional, recommended for the demo)
Records every agent step and Gemini call (input, output, model, time) so you can debug the agents and
show judges a full trace of one battle.
1. Sign up at https://cloud.langfuse.com (free) → new project → **Settings → API Keys → Create**.
2. Put them in **your own `.env`** (never in chat, code or commits):
   `LANGFUSE_PUBLIC_KEY=pk-lf-...`, `LANGFUSE_SECRET_KEY=sk-lf-...`, `LANGFUSE_HOST=` the region URL shown
   with the keys (`https://cloud.langfuse.com` for EU, `https://us.cloud.langfuse.com` for US).
3. `python scripts/check_keys.py` → `LANGFUSE OK`. Restart the server, run a battle, open **Tracing** in Langfuse:
   `battle_run` → `agent:scout` → `agent:tactician` (→ `gemini:tactician`) → `agent:critic` (→ `engine_guard`
   when the code overrules the model) → `agent:chief`.

Without keys tracing is off and nothing changes. What is sent: prompt text (base facts, simulator results),
agent messages, model names, timings. Never screenshots or API keys.

## Rules we agreed in hour 0

**Data formats are frozen.** [shared/schemas.py](shared/schemas.py) is the contract between modules. Don't change it without telling the leader.
- Grid is 44×44. A building's `x,y` is its **top-left tile**. Heatmap and trap map are indexed `[y][x]`.
- A building's `type` must be a key in [data/game_stats.json](data/game_stats.json) (e.g. `inferno_tower`). Its `id` is the type plus a number (`inferno_tower_1`).
- Walls are a list of tiles, not buildings.
- **Agents never make up numbers.** Every `AgentEvent` cites `evidence` (`source` + `ref`) from a tool result.

**Git**
- Work on your own branch (`ml`, `engine`, `agents`, `frontend`, `leader`). Merge to `main` only when the viewer still works.
- Never commit `.env` or API keys.

**Check-ins:** 5 minutes at hours **5, 8, 13, 17, 20**. Each person says what works, what's blocked, and what's next.

**Scope:** no extras until must-haves 1–4 work from start to finish. **Code freeze at hour 20.**

## Phase checkpoints

| Phase | Hours | Done when |
|---|---|---|
| 0. Kickoff | 0–1 | Every laptop shows the viewer; CoC profile returns; Gemini keys work |
| 1. Parallel start | 1–5 | First trained detector |
| 2. First full run | 5–8 | Base → engine → agents → UI works (with real Gemini agents) |
| 3. Both scenarios | 8–13 | Detector + grid live, reject/fix loop, Village Room + solver |
| 4. Production polish | 13–17 | Base editor, evaluation page, Langfuse, Docker, error handling |
| 5. Extras + freeze | 17–21 | War board, retrain, polish → freeze |
| 6. Pitch | 21–24 | Demo rehearsed 3×, backup video, slides |

## Repo map

```
shared/schemas.py        data contracts (BaseLayout, SimResult, AgentEvent, PlayerProfile)
data/game_stats.json     troop + defense stats (placeholders until verified)
data/demo_bases/         demo_01-03 (made-up TH12-14, regenerate: python -m data.make_demo_bases)
                         demo_04 = REAL TH5 enemy screenshot, scanned + editor-fixed (demo story: giants rejected -> balloons verified)
data/samples/            real screenshots for testing the detector (P2)
perception/grid_mapper.py  detection boxes -> 44x44 grid + walls from pixels (P2's YOLO plugs in here)
engine/                  heatmap, trap map, CC range, A* paths, damage, wall compartments
agents/battle_flow.py    Scout → Tactician ⇄ Critic (max 3) → Chief  (rule-based for now)
backend/                 FastAPI + WebSocket, security, SQLite, CoC client, Gemini helper (llm.py), uploads
frontend/dev_viewer.html throwaway viewer at /viewer (safety net)
ml/                      detector training notes
scripts/check_keys.py    Phase 0 key check
```
