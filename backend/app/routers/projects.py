from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from supabase import Client

from app.supabase_client import create_signed_download_url, get_current_user, get_supabase_admin, log_agent_execution

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    project_name: str = Field(..., min_length=2, max_length=200)
    description: Optional[str] = None
    target_disease: Optional[str] = None


class ProjectUpdate(BaseModel):
    project_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    description: Optional[str] = None
    target_disease: Optional[str] = None
    status: Optional[str] = None


def assert_project_owner(admin: Client, project_id: str, user_id: str) -> dict[str, Any]:
    resp = (
        admin.table("research_projects")
        .select("*")
        .eq("id", project_id)
        .eq("user_id", user_id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research project not found")
    return resp.data[0]


@router.get("")
def list_projects(
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> list[dict[str, Any]]:
    return (
        admin.table("research_projects")
        .select("*")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .execute()
        .data
    )


@router.post("")
def create_project(
    payload: ProjectCreate,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> dict[str, Any]:
    row = (
        admin.table("research_projects")
        .insert({
            "user_id": user["id"],
            "project_name": payload.project_name,
            "description": payload.description,
            "target_disease": payload.target_disease,
            "status": "active",
        })
        .execute()
        .data[0]
    )
    log_agent_execution(
        admin,
        project_id=row["id"],
        agent_name="Master Orchestrator Agent",
        task="Initialize research project workflow",
        status_value="completed",
        output_metadata={"project_id": row["id"]},
    )
    return row


@router.patch("/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields provided for update")
    return (
        admin.table("research_projects")
        .update(updates)
        .eq("id", project_id)
        .eq("user_id", user["id"])
        .execute()
        .data[0]
    )


@router.delete("/{project_id}")
def delete_project(
    project_id: str,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> dict[str, str]:
    assert_project_owner(admin, project_id, user["id"])
    admin.table("research_projects").delete().eq("id", project_id).eq("user_id", user["id"]).execute()
    return {"deleted_project_id": project_id}


@router.get("/{project_id}/overview")
def get_project_overview(
    project_id: str,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> dict[str, Any]:
    project = assert_project_owner(admin, project_id, user["id"])
    proteins = admin.table("protein_records").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
    protein_ids = [p["id"] for p in proteins]
    analyses = admin.table("protein_analyses").select("*").in_("protein_id", protein_ids).order("created_at", desc=True).execute().data if protein_ids else []
    binding_sites = admin.table("binding_sites").select("*").in_("protein_id", protein_ids).order("created_at", desc=True).execute().data if protein_ids else []
    ligands = admin.table("ligand_records").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
    docking_jobs = admin.table("docking_jobs").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
    job_ids = [j["id"] for j in docking_jobs]
    docking_results = admin.table("docking_results").select("*").in_("docking_job_id", job_ids).order("docking_score").execute().data if job_ids else []
    result_ids = [r["id"] for r in docking_results]
    interactions = admin.table("interaction_results").select("*").in_("docking_result_id", result_ids).execute().data if result_ids else []
    agent_executions = admin.table("agent_executions").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
    visualisations = admin.table("pymol_visualisations").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
    for v in visualisations:
        if v.get("image_storage_path"):
            v["image_signed_url"] = create_signed_download_url(admin, v["image_storage_path"], user["id"])
        if v.get("session_storage_path"):
            v["session_signed_url"] = create_signed_download_url(admin, v["session_storage_path"], user["id"])
    literature = admin.table("literature_references").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
    reports = admin.table("research_reports").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
    for r in reports:
        if r.get("storage_path"):
            r["signed_url"] = create_signed_download_url(admin, r["storage_path"], user["id"])

    return {
        "project": project,
        "proteins": proteins,
        "analyses": analyses,
        "binding_sites": binding_sites,
        "ligands": ligands,
        "docking_jobs": docking_jobs,
        "docking_results": docking_results,
        "interactions": interactions,
        "agent_executions": agent_executions,
        "visualisations": visualisations,
        "literature": literature,
        "reports": reports,
    }
