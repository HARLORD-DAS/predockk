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

    # Existing Supabase project credentials (never hardcode keys)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    # Local scientific binaries & MCP bridge
    vina_bin_path: str = str(BASE_DIR / "bin" / "vina.exe")
    pymol_bin_path: str = r"C:\Users\KARTHIK\AppData\Local\Schrodinger\PyMOL2\Scripts\pymol.exe"
    pymol_mcp_python: str = r"C:\Users\KARTHIK\.gemini\antigravity\scratch\pymol-mcp\venv\Scripts\python.exe"
    pymol_mcp_script: str = r"C:\Users\KARTHIK\.gemini\antigravity\scratch\pymol-mcp\pymol_mcp_server.py"
    pymol_socket_host: str = "localhost"
    pymol_socket_port: int = 9876

    # Upload & working directory safety limits
    max_protein_upload_bytes: int = 50 * 1024 * 1024  # 50 MB
    max_ligand_upload_bytes: int = 20 * 1024 * 1024   # 20 MB
    work_dir: str = str(BASE_DIR / "work")

    @property
    def is_supabase_configured(self) -> bool:
        return bool(
            self.supabase_url.strip()
            and self.supabase_anon_key.strip()
            and self.supabase_service_role_key.strip()
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    Path(settings.work_dir).mkdir(parents=True, exist_ok=True)
    return settings
