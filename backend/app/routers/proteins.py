import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from supabase import Client

from app.agents.orchestrator import PreDockOrchestrator
from app.config import Settings, get_settings
from app.routers.projects import assert_project_owner
from app.services.binding_site_service import identify_binding_sites, verify_search_box_covers_pocket
from app.services.protein_service import validate_protein_upload
from app.supabase_client import (
    download_private_bytes,
    get_current_user,
    get_supabase_admin,
    sanitize_filename,
    upload_private_bytes,
)

router = APIRouter(tags=["proteins"])


class BindingSiteDetectRequest(BaseModel):
    known_residue_numbers: Optional[list[int]] = None
    literature_hint: Optional[str] = None


class BindingSiteConfirmRequest(BaseModel):
    chain_id: Optional[str] = None
    center_x: float
    center_y: float
    center_z: float
    size_x: float = Field(..., gt=0, le=80)
    size_y: float = Field(..., gt=0, le=80)
    size_z: float = Field(..., gt=0, le=80)
    confirmation_status: str = Field(default="confirmed", pattern="^(confirmed|rejected)$")


class RevalidateProteinRequest(BaseModel):
    preferred_chain: Optional[str] = None


@router.post("/api/projects/{project_id}/proteins/upload")
async def upload_protein(
    project_id: str,
    file: UploadFile = File(...),
    preferred_chain: Optional[str] = Form(default=None),
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    assert_project_owner(admin, project_id, user["id"])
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

    admin.table("protein_records").insert({
        "id": protein_id,
        "project_id": project_id,
        "user_id": user["id"],
        "protein_name": safe_name.rsplit(".", 1)[0],
        "original_filename": safe_name,
        "storage_path": full_path,
        "structure_format": fmt,
        "selected_chain": preferred_chain,
        "validation_status": "analyzing",
    }).execute()

    orch = PreDockOrchestrator(admin, cfg)
    analysis_bundle = orch.run_protein_analysis_agent(
        user_id=user["id"],
        project_id=project_id,
        protein_id=protein_id,
        preferred_chain=preferred_chain,
    )
    updated_protein = admin.table("protein_records").select("*").eq("id", protein_id).single().execute().data
    return {"protein": updated_protein, **analysis_bundle}


@router.post("/api/proteins/{protein_id}/revalidate")
def revalidate_protein(
    protein_id: str,
    payload: RevalidateProteinRequest,
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
    cfg: Settings = Depends(get_settings),
) -> dict[str, Any]:
    prot = admin.table("protein_records").select("*").eq("id", protein_id).eq("user_id", user["id"]).single().execute().data
    next_ver = int(prot.get("structure_version") or 1) + 1
    admin.table("protein_records").update({"structure_version": next_ver}).eq("id", protein_id).execute()
    orch = PreDockOrchestrator(admin, cfg)
    bundle = orch.run_protein_analysis_agent(
        user_id=user["id"],
        project_id=prot["project_id"],
        protein_id=protein_id,
        preferred_chain=payload.preferred_chain,
    )
    updated = admin.table("protein_records").select("*").eq("id", protein_id).single().execute().data
    return {"protein": updated, **bundle}


@router.get("/api/proteins/{protein_id}/structure")
def get_protein_structure_text(
    protein_id: str,
    variant: str = "processed",
    user: dict[str, str] = Depends(get_current_user),
    admin: Client = Depends(get_supabase_admin),
) -> PlainTextResponse:
    prot = admin.table("protein_records").select("*").eq("id", protein_id).eq("user_id", user["id"]).single().execute().data
    path = (
        prot.get("processed_storage_path") or prot["storage_path"]
        if variant == "processed"
        else prot["storage_path"]
    )
    content = download_private_bytes(admin, path, user["id"]).decode("utf-8", errors="replace")
    return PlainTextResponse(content=content, media_type="text/plain")


@router.post("/api/proteins/{protein_id}/binding-sites/detect")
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
    return [
        admin.table("binding_sites").insert({"protein_id": protein_id, **s}).execute().data[0]
        for s in sites
    ]


@router.patch("/api/binding-sites/{binding_site_id}/confirm")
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
