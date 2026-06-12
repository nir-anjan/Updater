from __future__ import annotations

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    github_pat: str
    github_repos: str       # comma-separated "owner/repo,owner/repo2"
    github_username: str
    report_timezone: str = "Asia/Kolkata"
    gemini_api_key: str
    slack_bot_token: str | None = None
    slack_user_id: str | None = None
    slack_signing_secret: str | None = None

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @model_validator(mode="after")
    def check_repos_format(self) -> "Settings":
        for repo in self.repo_list:
            if "/" not in repo:
                raise ValueError(f"GITHUB_REPOS entry '{repo}' must be in 'owner/repo' format.")
        return self

    @property
    def repo_list(self) -> list[str]:
        return [r.strip() for r in self.github_repos.split(",") if r.strip()]
