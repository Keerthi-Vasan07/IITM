# IITM 3D Infrastructure Digital Twin
React + TypeScript + Vite + React Three Fiber/Drei + GSAP + Zustand frontend; FastAPI + SQLAlchemy backend (SQLite default, PostgreSQL via `DATABASE_URL`).
## Run
`./start.sh` or separately: `cd backend && pip install -r requirements.txt && uvicorn app:app --port 8000` and `cd frontend && npm install && npm run dev` -> http://localhost:5173 (Vite proxies /api).
Build: `cd frontend && npm run build`. Tests: `cd backend && pytest`. API docs: http://localhost:8000/docs
## Use
- Explore: click a rack -> camera flies to its front; inventory on the right (40%). Drag equipment onto the rack; it snaps to U slots (U1 bottom). Select equipment to see owner, power chain, move to U, or remove.
- Build: "+ New RAC" (Racks tab) then click the floor to place; click a placed rack to pick it up; R rotates; Unplace/Delete in toolbar. Placement is grid-snapped (GRID_SIZE) and rejected across zone boundaries or on overlap.
- Search tab finds RAC/machine/person/PDU/UPS/MCB/DB; selecting flies to its rack. Dashboard tab shows database statistics.
Seed data is DEMO data. Room size (ROOM_W/ROOM_D = 20x15 m) is a placeholder; frontend constants are in `frontend/src/api.ts` and must match the backend env.
Known gaps: no undo/redo, no Alembic migrations, no GLB models (equipment is procedural), no layout snapshot UI, no browser E2E tests.
