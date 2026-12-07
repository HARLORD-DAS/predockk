import re
from datetime import datetime, timezone
from typing import Any, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import Client, create_client

from app.config import Settings, get_settings

bearer_scheme = HTTPBearer(auto_error=False)

ALLOWED_BUCKETS = {
    "protein-originals",
    "protein-processed",
    "ligand-originals",
    "ligand-prepared",
    "docking-results",
    "visualisations",
    "research-reports",
}


def sanitize_filename(filename: str) -> str:
    """Strip directory components and unsafe characters to prevent path traversal."""
    base = filename.replace("\\", "/").split("/")[-1].strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("Invalid filename")
    return cleaned


def validate_storage_path(storage_path: str, expected_user_id: str) -> str:
    """Ensure storage path has no traversal segments and is scoped to expected_user_id."""
    normalized = storage_path.replace("\\", "/").lstrip("/")
    parts = [p for p in normalized.split("/") if p]
    if not parts or any(p in {".", ".."} for p in parts):
        raise ValueError("Unsafe storage path")
    if parts[0] != expected_user_id:
        raise PermissionError("Storage path does not belong to the authenticated user")
    return "/".join(parts)


def get_supabase_admin(settings: Settings = Depends(get_settings)) -> Client:
    if not settings.is_supabase_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Supabase is not configured in backend/.env. Set SUPABASE_URL, "
                "SUPABASE_ANON_KEY, and SUPABASE_SERVICE_ROLE_KEY for your existing Supabase project."
            ),
        )
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def create_admin_client(settings: Settings) -> Client:
    if not settings.is_supabase_configured:
        raise RuntimeError(
            "Supabase credentials missing. Configure SUPABASE_URL, SUPABASE_ANON_KEY, and SUPABASE_SERVICE_ROLE_KEY."
        )
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    if not settings.is_supabase_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase credentials are not configured in backend/.env.",
        )
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Supabase Bearer access token",
        )
    client = create_client(settings.supabase_url, settings.supabase_anon_key)
    try:
        user_resp = client.auth.get_user(credentials.credentials)
        user = getattr(user_resp, "user", None)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session token")
        user_id = str(user.id)
        email = getattr(user, "email", "") or ""
        # Ensure public.users profile row exists
        admin = create_admin_client(settings)
        admin.table("users").upsert({"id": user_id, "email": email}).execute()
        return {"id": user_id, "email": email}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Supabase authentication failed: {exc}",
        ) from exc


def upload_private_bytes(
    admin: Client,
    bucket: str,
    storage_path: str,
    data: bytes,
    content_type: str = "application/octet-stream",
) -> str:
    if bucket not in ALLOWED_BUCKETS:
        raise ValueError(f"Disallowed storage bucket: {bucket}")
    admin.storage.from_(bucket).upload(
        path=storage_path,
        file=data,
        file_options={"content-type": content_type, "upsert": "false"},
    )
    return f"{bucket}/{storage_path}"


def download_private_bytes(admin: Client, full_storage_path: str, expected_user_id: str) -> bytes:
    """Download bytes from '<bucket>/<user_id>/...' after verifying ownership prefix."""
    if "/" not in full_storage_path:
        raise ValueError("Invalid storage path format")
    bucket, rel_path = full_storage_path.split("/", 1)
    if bucket not in ALLOWED_BUCKETS:
        raise ValueError(f"Disallowed storage bucket: {bucket}")
    safe_rel = validate_storage_path(rel_path, expected_user_id)
    return admin.storage.from_(bucket).download(safe_rel)


def create_signed_download_url(
    admin: Client,
    full_storage_path: str,
    expected_user_id: str,
    expires_in: int = 900,
) -> str:
    if "/" not in full_storage_path:
        raise ValueError("Invalid storage path format")
    bucket, rel_path = full_storage_path.split("/", 1)
    if bucket not in ALLOWED_BUCKETS:
        raise ValueError(f"Disallowed storage bucket: {bucket}")
    safe_rel = validate_storage_path(rel_path, expected_user_id)
    res = admin.storage.from_(bucket).create_signed_url(safe_rel, expires_in)
    if isinstance(res, dict):
        return res.get("signedURL") or res.get("signedUrl") or ""
    return getattr(res, "signed_url", "") or ""


def log_agent_execution(
    admin: Client,
    project_id: str,
    agent_name: str,
    task: str,
    status_value: str,
    input_metadata: Optional[dict[str, Any]] = None,
    output_metadata: Optional[dict[str, Any]] = None,
    error_message: Optional[str] = None,
    execution_id: Optional[str] = None,
) -> str:
    now_iso = datetime.now(timezone.utc).isoformat()
    if execution_id is None:
        payload = {
            "project_id": project_id,
            "agent_name": agent_name,
            "task": task,
            "input_metadata": input_metadata or {},
            "output_metadata": output_metadata or {},
            "execution_status": status_value,
            "error_message": error_message,
            "started_at": now_iso,
            "completed_at": now_iso if status_value in {"completed", "failed"} else None,
        }
        resp = admin.table("agent_executions").insert(payload).execute()
        return resp.data[0]["id"]
    update_payload: dict[str, Any] = {
        "execution_status": status_value,
        "output_metadata": output_metadata or {},
        "error_message": error_message,
    }
    if status_value in {"completed", "failed"}:
        update_payload["completed_at"] = now_iso
    admin.table("agent_executions").update(update_payload).eq("id", execution_id).execute()
    return execution_id
