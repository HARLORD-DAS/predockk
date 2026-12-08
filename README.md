# PreDock AI

Structure-based molecular docking and ligand screening platform backed by Supabase (PostgreSQL, Auth, Private Storage, Realtime, RLS), FastAPI, Biopython, RDKit, Meeko, AutoDock Vina, and optional PyMOL MCP integration.

## Prerequisites

- Node.js 20+ and npm
- Python 3.11 (recommended; use a version compatible with packages in `backend/requirements.txt`)
- A Supabase project with the required database schema, policies, storage buckets, and Realtime configuration
- Optional local scientific tools: AutoDock Vina and PyMOL/PyMOL MCP. The web application and API can start without these binaries, but docking/visualisation capabilities will be unavailable.

## Configure Supabase

1. Review `supabase/migrations/001_predock_schema.sql` against your existing project, then apply it in the Supabase SQL Editor. Do not blindly reapply schema changes to a populated project.
2. Copy `backend/.env.example` to `backend/.env` and set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_SERVICE_ROLE_KEY`.
3. Copy `frontend/.env.example` to `frontend/.env.local` and set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`. The service-role key must never be placed in frontend variables.
4. Set `CORS_ORIGINS` to the exact frontend origin(s) used by your deployment.
5. Configure optional scientific executable paths in `backend/.env`. Use absolute paths appropriate to your OS; leave them blank when unavailable.

## Run locally (Windows PowerShell)

Backend, from the repository root:

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env with your Supabase credentials and optional tool paths
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend, in a second terminal:

```powershell
cd frontend
npm ci
Copy-Item .env.example .env.local
# Edit .env.local with your Supabase URL and anon key
npm run dev
```

Open the Vite URL shown in the terminal (normally http://localhost:5173). The Vite development proxy forwards `/api` requests to `http://127.0.0.1:8000`. For a separately hosted frontend, set `VITE_API_BASE_URL` to the deployed API origin and configure backend CORS accordingly.

## Verify

```powershell
# Backend API health and interactive docs
Invoke-RestMethod http://127.0.0.1:8000/api/health
# Frontend production build
cd frontend
npm run build
```

Backend tests:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

Some scientific integration tests require a local 1RQF fixture and/or configured Vina and PyMOL MCP tools; those are optional and are skipped when not configured. A passing API health check does not establish that molecular preparation or docking results are scientifically valid.

## Deployment notes

The API requires a persistent backend environment with compatible Python packages and any selected scientific binaries. Supabase credentials and the service-role key belong only in backend secret configuration. Configure frontend build-time variables separately. Do not commit either `.env` file. Review storage policies, database migrations, upload limits, and scientific workflow validation before exposing the service publicly.
