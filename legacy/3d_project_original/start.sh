#!/usr/bin/env bash
# Starts backend (:8000) and frontend (:5173). Requires Python 3.10+ and Node 18+.
set -e
(cd backend && pip install -q -r requirements.txt && uvicorn app:app --port 8000) &
(cd frontend && npm install --silent && npm run dev -- --host) &
wait
