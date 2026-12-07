from pathlib import Path
from typing import Any, Optional
import uuid

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from supabase import Client

from app.agents.orchestrator import PreDockOrchestrator
from app.config import Settings, get_settings
from app.services.binding_site_service import identify_binding_sites, verify_search_box_covers_pocket
from app.services.ligand_service import search_chembl_compounds, search_pubchem_compounds
from app.services.protein_service import validate_protein_upload
from app.supabase_client import (
    create_signed_download_url,
    download_private_bytes,
    get_current_user,
    get_supabase_admin,
    log_agent_execution,
    sanitize_filename,
    upload_private_bytes,
)

settings = get_settings()
app = FastAPI(title=settings.app_name, version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ProjectCreate(BaseModel):
    project_name: str = Field(..., min_length=2, max_length=200)
    description: Optional[str] = None
    target_disease: Optional[str] = None


class BindingSiteConfirmRequest(BaseModel):
    chain_id: Optional[str] = None
    center_x: float
    center_y: float
    center_z: float
    size_x: float = Field(..., gt=0, le=80)
    size_y: float = Field(..., gt=0, le=80)
    size_z: float = Field(..., gt=0, le=80)
    confirmation_status: str = Field(default="confirmed", pattern="^(confirmed|rejected)$")


class BindingSiteDetectRequest(BaseModel):
    known_residue_numbers: Optional[list[int]] = None
    literature_hint: Optional[str] = None


class LigandCreateRequest(BaseModel):
    ligand_name: str = Field(..., min_length=1, max_length=200)
    smiles: Optional[str] = None
    pubchem_id: Optional[str] = None
    chembl_id: Optional[str] = None


class DockingJobCreateRequest(BaseModel):
    protein_id: str
    ligand_id: str
    binding_site_id: str
    exhaustiveness: int = Field(default=8, ge=1, le=32)
    num_modes: int = Field(default=9, ge=1, le=20)
    random_seed: int = Field(default=42)


class PyMOLVisualiseRequest(BaseModel):
    protein_id: str
    docking_result_id: Optional[str] = None
    binding_site_id: Optional[str] = None


class LiteratureSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=300)
    limit: int = Field(default=8, ge=1, le=20)


class ReportCreateRequest(BaseModel):
    report_title: str = Field(default="PreDock AI Computational Screening Report", min_length=2, max_length=200)


def _assert_project_owner(admin: Client, project_id: str, user_id: str) -> dict[str, Any]:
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


@app.get("/api/health")
def health(cfg: Settings = Depends(get_settings)) -> dict[str, Any]:
    return {
        "status": "ok",
        "supabase_configured": cfg.is_supabase_configured,
        "vina_available": Path(cfg.vina_bin_path).exists(),
        "pymol_available": Path(cfg.pymol_bin_path).exists(),
        "pymol_mcp_script_exists": Path(cfg.pymol_mcp_script).exists(),
    }


@app.get("/api/projects")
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


@app.post("/api/projects")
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


@app.get("/api/projects/{project_id}/overview")
def get_project_overview(
    project_id: str,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> dict[str, Any]:
    project = _assert_project_owner(admin, project_id, user["id"])
    proteins = admin.table("protein_records").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
    protein_ids = [p["id"] for p in proteins]
    analyses = admin.table("protein_analyses").select("*").in_("protein_id", protein_ids).execute().data if protein_ids else []
    binding_sites = admin.table("binding_sites").select("*").in_("protein_id", protein_ids).execute().data if protein_ids else []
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


@app.post("/api/projects/{project_id}/proteins/upload")
async def upload_protein(
    project_id: str,
    file: UploadFile = File(...),
    preferred_chain: Optional[str] = Form(default=None),
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _assert_project_owner(admin, project_id, user["id"])
    safe_name = sanitize_filename(file.filename or "protein.pdb")
    raw_bytes = await file.read()
    try:
        fmt = validate_protein_upload(safe_name, file.content_type, len(raw_bytes), cfg.max_protein_upload_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    protein_id = str(uuid.uuid4())
    storage_rel = f"{user['id']}/{project_id}/{protein_id}/{safe_name}"
    full_path = upload_private_bytes(
        admin,
        bucket="protein-originals",
        storage_path=storage_rel,
        data=raw_bytes,
        content_type=file.content_type or "chemical/x-pdb",
    )

    protein_row = admin.table("protein_records").insert({
        "id": protein_id,
        "project_id": project_id,
        "user_id": user["id"],
        "protein_name": safe_name.rsplit(".", 1)[0],
        "original_filename": safe_name,
        "storage_path": full_path,
        "structure_format": fmt,
        "selected_chain": preferred_chain,
        "validation_status": "analyzing",
    }).execute().data[0]

    orch = PreDockOrchestrator(admin, cfg)
    analysis_bundle = orch.run_protein_analysis_agent(
        user_id=user["id"],
        project_id=project_id,
        protein_id=protein_id,
        preferred_chain=preferred_chain,
    )
    updated_protein = admin.table("protein_records").select("*").eq("id", protein_id).single().execute().data
    return {
        "protein": updated_protein,
        **analysis_bundle,
    }


@app.post("/api/proteins/{protein_id}/binding-sites/detect")
def detect_binding_sites(
    protein_id: str,
    payload: BindingSiteDetectRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> list[dict[str, Any]]:
    prot = admin.table("protein_records").select("*").eq("id", protein_id).eq("user_id", user["id"]).single().execute().data
    raw_bytes = download_private_bytes(admin, prot["storage_path"], user["id"])
    sites = identify_binding_sites(
        raw_bytes=raw_bytes,
        structure_format=prot["structure_format"],
        selected_chain=prot.get("selected_chain") or "A",
        known_residue_numbers=payload.known_residue_numbers,
        literature_hint=payload.literature_hint,
    )
    created = []
    for s in sites:
        created.append(admin.table("binding_sites").insert({"protein_id": protein_id, **s}).execute().data[0])
    return created


@app.patch("/api/binding-sites/{binding_site_id}/confirm")
def confirm_binding_site(
    binding_site_id: str,
    payload: BindingSiteConfirmRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> dict[str, Any]:
    site = admin.table("binding_sites").select("*").eq("id", binding_site_id).single().execute().data
    prot = admin.table("protein_records").select("*").eq("id", site["protein_id"]).eq("user_id", user["id"]).single().execute().data
    raw_bytes = download_private_bytes(admin, prot["storage_path"], user["id"])
    box_check = verify_search_box_covers_pocket(
        raw_bytes,
        prot["structure_format"],
        {**site, **payload.model_dump()},
    )
    updated = (
        admin.table("binding_sites")
        .update({
            "chain_id": payload.chain_id or site.get("chain_id"),
            "center_x": payload.center_x,
            "center_y": payload.center_y,
            "center_z": payload.center_z,
            "size_x": payload.size_x,
            "size_y": payload.size_y,
            "size_z": payload.size_z,
            "confirmation_status": payload.confirmation_status,
        })
        .eq("id", binding_site_id)
        .execute()
        .data[0]
    )
    return {"binding_site": updated, "pocket_coverage": box_check}


@app.get("/api/ligands/search")
async def search_external_ligands(
    q: str,
    source: str = "all",
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    pubchem = await search_pubchem_compounds(q) if source in {"all", "pubchem"} else []
    chembl = await search_chembl_compounds(q) if source in {"all", "chembl"} else []
    return {"results": pubchem + chembl}


@app.post("/api/projects/{project_id}/ligands")
def add_ligand_from_smiles(
    project_id: str,
    payload: LigandCreateRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _assert_project_owner(admin, project_id, user["id"])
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


@app.post("/api/projects/{project_id}/ligands/upload")
async def upload_ligand_file(
    project_id: str,
    file: UploadFile = File(...),
    ligand_name: Optional[str] = Form(default=None),
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _assert_project_owner(admin, project_id, user["id"])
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


@app.post("/api/projects/{project_id}/docking-jobs")
def launch_docking_job(
    project_id: str,
    payload: DockingJobCreateRequest,
    background_tasks: BackgroundTasks,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _assert_project_owner(admin, project_id, user["id"])
    prot = admin.table("protein_records").select("*").eq("id", payload.protein_id).eq("project_id", project_id).single().execute().data
    site = admin.table("binding_sites").select("*").eq("id", payload.binding_site_id).eq("protein_id", payload.protein_id).single().execute().data
    if site["confirmation_status"] != "confirmed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirm the binding site coordinates before launching molecular docking.",
        )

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


@app.post("/api/projects/{project_id}/visualise")
async def create_visualisation(
    project_id: str,
    payload: PyMOLVisualiseRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _assert_project_owner(admin, project_id, user["id"])
    orch = PreDockOrchestrator(admin, cfg)
    return await orch.run_pymol_visualisation_agent(
        user_id=user["id"],
        project_id=project_id,
        protein_id=payload.protein_id,
        docking_result_id=payload.docking_result_id,
        binding_site_id=payload.binding_site_id,
    )


@app.post("/api/projects/{project_id}/literature/search")
async def search_project_literature(
    project_id: str,
    payload: LiteratureSearchRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> list[dict[str, Any]]:
    _assert_project_owner(admin, project_id, user["id"])
    orch = PreDockOrchestrator(admin, cfg)
    return await orch.run_literature_research_agent(project_id, payload.query, payload.limit)


@app.post("/api/projects/{project_id}/reports")
def create_project_report(
    project_id: str,
    payload: ReportCreateRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _assert_project_owner(admin, project_id, user["id"])
    orch = PreDockOrchestrator(admin, cfg)
    return orch.run_validation_and_reporting_agent(user["id"], project_id, payload.report_title)


@app.get("/api/storage/signed-url")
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
