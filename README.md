# PreDock AI

Structure-based molecular docking and ligand screening platform backed by Supabase (PostgreSQL, Auth, Private Storage, Realtime, RLS), FastAPI, Biopython, RDKit, Meeko, AutoDock Vina, and PyMOL MCP.

## Setup with Your Existing Supabase Project

1. **Apply the database schema, RLS policies, private buckets, and Realtime publication** (after inspecting your existing Supabase project to avoid conflicts):
   - Open your Supabase project SQL Editor and run [`supabase/migrations/001_predock_schema.sql`](supabase/migrations/001_predock_schema.sql).
2. **Configure backend environment** (`backend/.env` copied from `backend/.env.example`):
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `SUPABASE_SERVICE_ROLE_KEY` (kept strictly on the backend)
3. **Configure frontend environment** (`frontend/.env.local` copied from `frontend/.env.example`):
   - `VITE_SUPABASE_URL`
   - `VITE_SUPABASE_ANON_KEY`
4. **Run backend and frontend**:
   - Backend: `backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000` (from `backend/`)
   - Frontend: `npm.cmd run dev` (from `frontend/`)
