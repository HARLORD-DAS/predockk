from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from supabase import Client

from app.agents.orchestrator import PreDockOrchestrator
from app.config import Settings, get_settings
from app.routers.projects import assert_project_owner
from app.supabase_client import create_signed_download_url, get_current_user, get_supabase_admin

router = APIRouter(tags=["workspace"])


class PyMOLVisualiseRequest(BaseModel):
    protein_id: str
    docking_result_id: Optional[str] = None
    binding_site_id: Optional[str] = None


class LiteratureSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=300)
    limit: int = Field(default=8, ge=1, le=20)


class ReportCreateRequest(BaseModel):
    report_title: str = Field(default="PreDock AI Computational Screening Report", min_length=2, max_length=200)


@router.post("/api/projects/{project_id}/visualise")
async def create_visualisation(
    project_id: str,
    payload: PyMOLVisualiseRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
    orch = PreDockOrchestrator(admin, cfg)
    return await orch.run_pymol_visualisation_agent(
        user_id=user["id"],
        project_id=project_id,
        protein_id=payload.protein_id,
        docking_result_id=payload.docking_result_id,
        binding_site_id=payload.binding_site_id,
    )


@router.post("/api/projects/{project_id}/literature/search")
async def search_project_literature(
    project_id: str,
    payload: LiteratureSearchRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> list[dict[str, Any]]:
    assert_project_owner(admin, project_id, user["id"])
    orch = PreDockOrchestrator(admin, cfg)
    return await orch.run_literature_research_agent(project_id, payload.query, payload.limit)


@router.post("/api/projects/{project_id}/reports")
def create_project_report(
    project_id: str,
    payload: ReportCreateRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
    orch = PreDockOrchestrator(admin, cfg)
    return orch.run_validation_and_reporting_agent(user["id"], project_id, payload.report_title)


@router.get("/api/storage/signed-url")
def get_signed_url(
    storage_path: str,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> dict[str, str]:
    try:
        url = create_signed_download_url(admin, storage_path, user["id"])
        return {"signed_url": url}
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
