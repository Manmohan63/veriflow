"""Configuration settings for the VeriFlow QA engine."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENGINE_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=str(ENGINE_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "VeriFlow Autonomous QA Engine"
    app_version: str = "1.0.0"
    environment: str = Field(default="production", validation_alias=AliasChoices("VERIFLOW_ENV", "ENVIRONMENT"))
    log_level: str = Field(default="INFO", validation_alias=AliasChoices("VERIFLOW_LOG_LEVEL", "LOG_LEVEL"))

    host: str = Field(default="0.0.0.0", validation_alias=AliasChoices("VERIFLOW_HOST", "HOST"))
    port: int = Field(default=8000, validation_alias=AliasChoices("VERIFLOW_PORT", "PORT"))
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])

    gemini_api_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "VERIFLOW_GEMINI_API_KEY"),
    )
    gemini_model: str = Field(
        default="gemini-2.5-flash",
        validation_alias=AliasChoices("GEMINI_MODEL", "VERIFLOW_GEMINI_MODEL"),
    )
    gemini_timeout_seconds: float = Field(default=30.0)

    headless: bool = Field(default=True, validation_alias=AliasChoices("VERIFLOW_HEADLESS", "HEADLESS"))
    default_viewport_width: int = Field(default=1280)
    default_viewport_height: int = Field(default=800)
    default_timeout_ms: int = Field(
        default=5000,
        validation_alias=AliasChoices("VERIFLOW_DEFAULT_TIMEOUT_MS", "DEFAULT_TIMEOUT_MS"),
    )
    navigation_timeout_ms: int = Field(
        default=30000,
        validation_alias=AliasChoices("VERIFLOW_NAVIGATION_TIMEOUT_MS", "NAVIGATION_TIMEOUT_MS"),
    )
    settle_delay_ms: int = Field(default=250)
    max_steps_per_run: int = Field(
        default=20,
        validation_alias=AliasChoices("VERIFLOW_MAX_STEPS_PER_RUN", "MAX_STEPS_PER_RUN"),
    )
    max_dom_elements: int = Field(default=150)
    healing_min_confidence: float = Field(default=0.40)

    artifacts_dir: Path = Field(default=ENGINE_ROOT / "artifacts")
    database_path: Path = Field(default=ENGINE_ROOT / "data" / "veriflow.db")
    ui_graph_path: Path = Field(default=ENGINE_ROOT / "data" / "ui_state_graph.json")
    dashboard_internal_url: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("VERIFLOW_DASHBOARD_INTERNAL_URL",),
    )

    # Optional Knowledge Graph Track (Neo4j) settings
    neo4j_uri: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("NEO4J_URI", "VERIFLOW_NEO4J_URI"),
    )
    neo4j_username: str = Field(
        default="neo4j",
        validation_alias=AliasChoices("NEO4J_USERNAME", "NEO4J_USER"),
    )
    neo4j_password: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("NEO4J_PASSWORD", "VERIFLOW_NEO4J_PASSWORD"),
    )
    neo4j_database: str = Field(
        default="neo4j",
        validation_alias=AliasChoices("NEO4J_DATABASE", "VERIFLOW_NEO4J_DATABASE"),
    )

    # Optional Issue Tracker Track (GitHub / Jira) settings
    github_repo: Optional[str] = Field(default=None, validation_alias=AliasChoices("GITHUB_REPO",))
    github_token: Optional[str] = Field(default=None, validation_alias=AliasChoices("GITHUB_TOKEN",))
    jira_base_url: Optional[str] = Field(default=None, validation_alias=AliasChoices("JIRA_BASE_URL",))
    jira_project_key: str = Field(default="QA", validation_alias=AliasChoices("JIRA_PROJECT_KEY",))
    jira_user_email: Optional[str] = Field(default=None, validation_alias=AliasChoices("JIRA_USER_EMAIL",))
    jira_api_token: Optional[str] = Field(default=None, validation_alias=AliasChoices("JIRA_API_TOKEN",))

    def resolve_neo4j_uri(self) -> Optional[str]:
        """Return live NEO4J_URI, checking os.environ first for dynamic overrides."""
        env_val = os.environ.get("NEO4J_URI")
        if env_val is not None:
            stripped = env_val.strip()
            return stripped if stripped else None
        if self.neo4j_uri:
            stripped = self.neo4j_uri.strip()
            return stripped if stripped else None
        return None

    def resolve_gemini_api_key(self) -> Optional[str]:
        """Return live GEMINI_API_KEY, checking os.environ first for dynamic overrides."""
        env_val = os.environ.get("GEMINI_API_KEY")
        if env_val is not None:
            stripped = env_val.strip()
            return stripped if stripped else None
        if self.gemini_api_key:
            stripped = self.gemini_api_key.strip()
            return stripped if stripped else None
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance and ensure storage directories exist."""
    settings = Settings()
    settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    return settings
