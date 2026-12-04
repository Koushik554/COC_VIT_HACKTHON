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
| `WS /ws/battle/{id}` | stream of `AgentEvent` JSON, one per message |

Shapes: `shared/schemas.py`. Grids are `[y][x]`, 44×44.

## Pages (priority order)
1. **Battle Room**: base on canvas + heatmap/trap/CC toggles + troop paths + live agent chat with evidence chips and a ✓ Verified badge.
2. **Village Room**: upgrade timeline with war days locked.
3. **Base editor**: drag buildings, fix types; save as `source: "editor"`.
4. **Evaluation page**: mAP, % of claims with evidence, response time (Recharts).
