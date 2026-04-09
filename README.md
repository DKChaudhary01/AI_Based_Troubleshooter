<<<<<<< HEAD
# CTRL+YOU

CTRL+YOU is a Tauri + React troubleshooting app with a FastAPI backend.

## Project layout

- `frontend/`: React + Vite UI
- `backend/`: FastAPI API with SQLite persistence
- `src-tauri/`: Tauri desktop shell

## What the backend now provides

- Persistent analysis history in `backend/ctrl_you.db`
- Real API health checks for the top bar
- Dashboard stats and recent error feeds
- Saved error analyses from `/analyze-error`
- Stored auto-fix runs from `/apply-fix`
- System information from the local machine
- Chat assistant responses from `/ask`

## Run the project

### Browser mode

1. Install frontend dependencies:

```bash
cd frontend
npm install
```

2. Install backend dependencies:

```bash
cd backend
pip install -r requirements.txt
```

3. Start both services from the project root:

```bash
npm run stack
```

4. Open `http://localhost:1420`

### Tauri desktop mode

After installing the frontend and backend dependencies, run:

```bash
npm install
npm run dev
```

`tauri dev` now starts the Vite frontend and the FastAPI backend together through `scripts/dev.mjs`.

## API routes

- `GET /health`
- `GET /dashboard`
- `GET /history`
- `DELETE /history`
- `DELETE /history/{id}`
- `POST /analyze-error`
- `POST /ask`
- `GET /system-info`
- `POST /fix-plan`
- `POST /apply-fix`

## Notes

- The backend uses SQLite and stores data locally in `backend/ctrl_you.db`.
- The frontend still has a small local fallback for analysis/chat views if the API is down, but the main flow is now backend-driven.
=======
# AI_Based_Troubleshooter
>>>>>>> 100e20888c29085b730b33ab992f905b508d7c04
