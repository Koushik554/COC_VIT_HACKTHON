# M6: Dashboard

`dev_viewer.html` is a throwaway top-down viewer served at http://localhost:8000/viewer.
It's your **reference and safety net**: it shows how to call every endpoint. Build the real UI in `frontend/web`:

```bash
cd frontend
npx create-next-app@latest web --ts --tailwind --app --eslint
cd web && npm install react-konva konva recharts
npm run dev   # http://localhost:3000 (backend CORS already allows it)
```

## Backend contract (already working)
| Call | Returns |
|---|---|
| `GET /api/bases` | `["demo_01", ...]` |
| `GET /api/bases/{id}` | `BaseLayout` |
| `POST /api/bases/{id}/simulate` body `{"troops":["hog_rider"],"drop":[2,22]}` | `SimResult` |
| `PUT /api/bases/{id}` body `BaseLayout` | saves an editor base (`demo_*` ids are read-only) |
| `WS /ws/battle/{id}` | stream of `AgentEvent` JSON, one per message; `?replay=1` replays the last saved run |
| `GET /api/runs/{id}/latest` | the last saved agent run |
| `POST /api/profile/{tag}/refresh` | pulls the player from the CoC API → `PlayerProfile` (tag without `#`, e.g. `2PP`) |
| `GET /api/profile/{tag}` | saved `PlayerProfile` |
| `PATCH /api/profile/{tag}` body `{heroes_upgrading, builders_free, lab_busy_until, war_days}` | the manual edit form |
| `POST /api/upload/base?town_hall=N` (multipart `file`) | scans an enemy screenshot → `{base_id, detector: "yolo"\|"gemini", layout, warnings, detected}`; show the warnings, then open the base in the editor |
| `POST /api/upload/builder` (multipart `file`) | builder-menu screenshot → `suggested_edit` to pre-fill the profile edit form |
| `GET /api/eval` | evaluation page data: `evidence.percent`, `gemini` latency per purpose, `latency` per endpoint, `detector` (mAP or a `status`), `grid_mapper` |
| `POST /api/village/{tag}/plan` (optional body `{"start": ISO time, "goal": "attack with balloons"}`, goal ≤ 200 chars) | Village Room: `schedule` (hours from `start`, `lane` = builder number, `moved_for_war`), `unscheduled`, `war_windows`, `verified`, `focus` (task ids the Economy agent prioritised for the goal), `events` |

Shapes: `shared/schemas.py`. Grids are `[y][x]`, 44×44. Full interactive docs: http://localhost:8000/docs

**Security rule for the UI:** agent text, player names and base data are untrusted.
React escapes text by default; **never use `dangerouslySetInnerHTML`** on them.

## Pages (priority order)
1. **Battle Room**: base on canvas + heatmap/trap/CC toggles + troop paths + live agent chat with evidence chips and a ✓ Verified badge.
2. **Village Room**: upgrade timeline with war days locked.
3. **Base editor**: drag buildings, fix types; save as `source: "editor"`.
4. **Evaluation page**: mAP, % of claims with evidence, response time (Recharts).
