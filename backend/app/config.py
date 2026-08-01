from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", REPO_ROOT / ".demo.local.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    case_fingerprint_secret: str = "dev-only-change-me-before-any-real-use"
    fixture_env: str = "fiction-retail-enrichment"
    release_demo_case_id: str = "case-release-demo-001"
    anchor_asset_urn: str = "urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.customer,PROD)"
    demo_sandbox: bool = True
    demo_subject_id: str = "CUST-0042"

    duckdb_path: Path = REPO_ROOT / "data" / "sandbox.duckdb"
    sqlite_path: Path = REPO_ROOT / "data" / "cases.db"
    runtime_cases_dir: Path = REPO_ROOT / "runtime" / "cases"
    examples_cases_dir: Path = REPO_ROOT / "examples" / "cases"

    release_plan_json_url: str | None = None

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    datahub_mode: str = "fixture"  # fixture | gms (mcp/datahub = legacy aliases → same GMS client)
    datahub_gms_url: str | None = "http://localhost:8080"
    datahub_token: str | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_dirs(self) -> None:
        self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        self.runtime_cases_dir.mkdir(parents=True, exist_ok=True)
        self.examples_cases_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
