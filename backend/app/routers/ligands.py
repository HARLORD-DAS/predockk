from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from supabase import Client

from app.agents.orchestrator import PreDockOrchestrator
from app.config import Settings, get_settings
from app.routers.projects import assert_project_owner
from app.services.ligand_service import render_smiles_svg, search_chembl_compounds, search_pubchem_compounds
from app.supabase_client import get_current_user, get_supabase_admin, sanitize_filename

router = APIRouter(tags=["ligands"])


class LigandCreateRequest(BaseModel):
    ligand_name: str = Field(..., min_length=1, max_length=200)
    smiles: Optional[str] = None
    pubchem_id: Optional[str] = None
    chembl_id: Optional[str] = None


@router.get("/api/ligands/search")
async def search_external_ligands(
    q: str,
    source: str = "all",
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    pubchem = await search_pubchem_compounds(q) if source in {"all", "pubchem"} else []
    chembl = await search_chembl_compounds(q) if source in {"all", "chembl"} else []
    return {"results": pubchem + chembl}


@router.get("/api/ligands/preview-svg")
def preview_ligand_svg(
    smiles: str,
    user: dict[str, str] = Depends(get_current_user),
) -> Response:
    try:
        svg = render_smiles_svg(smiles)
        return Response(content=svg, media_type="image/svg+xml")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/api/projects/{project_id}/ligands")
def add_ligand_from_smiles(
    project_id: str,
    payload: LigandCreateRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
    orch = PreDockOrchestrator(admin, cfg)
    try:
        return orch.run_ligand_screening_agent(
            user_id=user["id"],
            project_id=project_id,
            ligand_name=payload.ligand_name,
            smiles=payload.smiles,
            pubchem_id=payload.pubchem_id,
            chembl_id=payload.chembl_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/api/projects/{project_id}/ligands/upload")
async def upload_ligand_file(
    project_id: str,
    file: UploadFile = File(...),
    ligand_name: Optional[str] = Form(default=None),
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
    safe_name = sanitize_filename(file.filename or "ligand.sdf")
    raw_bytes = await file.read()
    if len(raw_bytes) == 0 or len(raw_bytes) > cfg.max_ligand_upload_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid ligand file size")
    orch = PreDockOrchestrator(admin, cfg)
    try:
        return orch.run_ligand_screening_agent(
            user_id=user["id"],
            project_id=project_id,
            ligand_name=ligand_name or safe_name.rsplit(".", 1)[0],
            file_bytes=raw_bytes,
            filename=safe_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/api/projects/{project_id}/ligands/{ligand_id}")
def delete_ligand(
    project_id: str,
    ligand_id: str,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> dict[str, str]:
    assert_project_owner(admin, project_id, user["id"])
    admin.table("ligand_records").delete().eq("id", ligand_id).eq("project_id", project_id).execute()
    return {"deleted_ligand_id": ligand_id}
