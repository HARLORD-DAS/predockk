from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.routers import docking, ligands, projects, proteins, workspace

settings = get_settings()
app = FastAPI(title=settings.app_name, version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(projects.router)
app.include_router(proteins.router)
app.include_router(ligands.router)
app.include_router(docking.router)
app.include_router(workspace.router)


@app.get("/api/health")
def health(cfg: Settings = Depends(get_settings)) -> dict[str, Any]:
    return {
        "status": "ok",
        "supabase_configured": cfg.is_supabase_configured,
        "vina_available": Path(cfg.vina_bin_path).exists(),
        "pymol_available": Path(cfg.pymol_bin_path).exists(),
        "pymol_mcp_script_exists": Path(cfg.pymol_mcp_script).exists(),
    }
