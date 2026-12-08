from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PreDock AI API"
    app_env: str = "development"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Configure credentials in backend/.env. Never expose the service-role key to the frontend.
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    # Optional machine-specific tools; set absolute paths in backend/.env.
    # Empty defaults keep a fresh clone portable across Windows, macOS, and Linux.
    vina_bin_path: str = ""
    pymol_bin_path: str = ""
    pymol_mcp_python: str = ""
    pymol_mcp_script: str = ""
    pymol_socket_host: str = "localhost"
    pymol_socket_port: int = 9876

    max_protein_upload_bytes: int = 50 * 1024 * 1024
    max_ligand_upload_bytes: int = 20 * 1024 * 1024
    work_dir: str = str(BASE_DIR / "work")

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.supabase_url.strip() and self.supabase_anon_key.strip() and self.supabase_service_role_key.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    Path(settings.work_dir).mkdir(parents=True, exist_ok=True)
    return settings
