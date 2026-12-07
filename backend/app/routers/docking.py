from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from supabase import Client

from app.agents.orchestrator import PreDockOrchestrator
from app.config import Settings, get_settings
from app.routers.projects import assert_project_owner
from app.services.docking_service import pose_pdbqt_to_pdb
from app.supabase_client import download_private_bytes, get_current_user, get_supabase_admin

router = APIRouter(tags=["docking"])


class DockingJobCreateRequest(BaseModel):
    protein_id: str
    ligand_id: str
    binding_site_id: str
    exhaustiveness: int = Field(default=8, ge=1, le=32)
    num_modes: int = Field(default=9, ge=1, le=20)
    random_seed: int = Field(default=42)


class BatchDockingCreateRequest(BaseModel):
    protein_id: str
    ligand_ids: list[str] = Field(..., min_length=1, max_length=50)
    binding_site_id: str
    exhaustiveness: int = Field(default=8, ge=1, le=32)
    num_modes: int = Field(default=9, ge=1, le=20)
    random_seed: int = Field(default=42)


class RedockValidationRequest(BaseModel):
    protein_id: str
    binding_site_id: str
    resname: str = Field(..., min_length=1, max_length=10)
    exhaustiveness: int = Field(default=8, ge=1, le=32)
    num_modes: int = Field(default=9, ge=1, le=20)
    random_seed: int = Field(default=42)


def _validate_confirmed_docking_inputs(
    admin: Client,
    project_id: str,
    protein_id: str,
    binding_site_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    prot = admin.table("protein_records").select("*").eq("id", protein_id).eq("project_id", project_id).single().execute().data
    site = admin.table("binding_sites").select("*").eq("id", binding_site_id).eq("protein_id", protein_id).single().execute().data
    if site["confirmation_status"] != "confirmed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirm the binding site coordinates before launching molecular docking.",
        )
    return prot, site


@router.post("/api/projects/{project_id}/docking-jobs")
def launch_docking_job(
    project_id: str,
    payload: DockingJobCreateRequest,
    background_tasks: BackgroundTasks,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
    prot, site = _validate_confirmed_docking_inputs(admin, project_id, payload.protein_id, payload.binding_site_id)

    job = admin.table("docking_jobs").insert({
        "project_id": project_id,
        "protein_id": payload.protein_id,
        "ligand_id": payload.ligand_id,
        "binding_site_id": payload.binding_site_id,
        "protein_structure_version": prot["structure_version"],
        "docking_parameters": {
            "exhaustiveness": payload.exhaustiveness,
            "num_modes": payload.num_modes,
            "center": [site["center_x"], site["center_y"], site["center_z"]],
            "size": [site["size_x"], site["size_y"], site["size_z"]],
        },
        "execution_status": "queued",
        "random_seed": payload.random_seed,
    }).execute().data[0]

    orch = PreDockOrchestrator(admin, cfg)
    background_tasks.add_task(orch.run_docking_and_interaction_pipeline, user["id"], job["id"])
    return job


@router.post("/api/projects/{project_id}/docking-jobs/batch")
def launch_batch_docking_jobs(
    project_id: str,
    payload: BatchDockingCreateRequest,
    background_tasks: BackgroundTasks,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
    prot, site = _validate_confirmed_docking_inputs(admin, project_id, payload.protein_id, payload.binding_site_id)

    jobs = []
    for lig_id in payload.ligand_ids:
        job = admin.table("docking_jobs").insert({
            "project_id": project_id,
            "protein_id": payload.protein_id,
            "ligand_id": lig_id,
            "binding_site_id": payload.binding_site_id,
            "protein_structure_version": prot["structure_version"],
            "docking_parameters": {
                "exhaustiveness": payload.exhaustiveness,
                "num_modes": payload.num_modes,
                "center": [site["center_x"], site["center_y"], site["center_z"]],
                "size": [site["size_x"], site["size_y"], site["size_z"]],
            },
            "execution_status": "queued",
            "random_seed": payload.random_seed,
        }).execute().data[0]
        jobs.append(job)

    orch = PreDockOrchestrator(admin, cfg)
    background_tasks.add_task(orch.run_batch_docking_workflow, user["id"], project_id, [j["id"] for j in jobs])
    return {"queued_jobs": jobs}


@router.post("/api/projects/{project_id}/docking-jobs/redock")
def redock_cocrystallized_ligand(
    project_id: str,
    payload: RedockValidationRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
    orch = PreDockOrchestrator(admin, cfg)
    try:
        return orch.run_redocking_validation(
            user_id=user["id"],
            project_id=project_id,
            protein_id=payload.protein_id,
            binding_site_id=payload.binding_site_id,
            resname=payload.resname,
            exhaustiveness=payload.exhaustiveness,
            num_modes=payload.num_modes,
            random_seed=payload.random_seed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/api/docking-results/{result_id}/pose")
def get_docked_pose_pdb(
    result_id: str,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> PlainTextResponse:
    dres = admin.table("docking_results").select("*").eq("id", result_id).single().execute().data
    job = admin.table("docking_jobs").select("project_id").eq("id", dres["docking_job_id"]).single().execute().data
    assert_project_owner(admin, job["project_id"], user["id"])
    pose_pdbqt = download_private_bytes(admin, dres["pose_storage_path"], user["id"]).decode("utf-8", errors="replace")
    pose_pdb = pose_pdbqt_to_pdb(pose_pdbqt) or pose_pdbqt
    return PlainTextResponse(content=pose_pdb, media_type="text/plain")
