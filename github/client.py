from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytz
import requests

logger = logging.getLogger(__name__)

_BASE = "https://api.github.com"
_PER_PAGE = 100


class GitHubClient:
    def __init__(self, pat: str, report_timezone: str = "Asia/Kolkata") -> None:
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {pat}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )
        self._tz = pytz.timezone(report_timezone)

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------

    def _handle_rate_limit(self, resp: requests.Response) -> None:
        remaining = int(resp.headers.get("X-RateLimit-Remaining", 1))
        if remaining < 5:
            reset_at = int(resp.headers.get("X-RateLimit-Reset", 0))
            sleep_for = max(0, reset_at - int(time.time())) + 2
            logger.warning("Rate limit low (%d remaining). Sleeping %ds.", remaining, sleep_for)
            time.sleep(sleep_for)

    def _get_page(self, url: str, params: dict[str, Any]) -> requests.Response:
        for attempt in range(3):
            resp = self._session.get(url, params=params, timeout=30)
            self._handle_rate_limit(resp)

            if resp.status_code in (403, 429):
                retry_after = int(resp.headers.get("Retry-After", 60))
                logger.warning("Received %d; retrying after %ds.", resp.status_code, retry_after)
                time.sleep(retry_after)
                continue

            resp.raise_for_status()
            return resp

        resp.raise_for_status()
        return resp  # unreachable but satisfies type checker

    def _paginate(self, url: str, params: dict[str, Any] | None = None) -> list[dict]:
        params = {**(params or {}), "per_page": _PER_PAGE, "page": 1}
        results: list[dict] = []

        while True:
            resp = self._get_page(url, params)
            data = resp.json()

            if isinstance(data, list):
                results.extend(data)
                if len(data) < _PER_PAGE:
                    break
            else:
                results.append(data)
                break

            # Follow GitHub's Link header if present
            link = resp.headers.get("Link", "")
            if 'rel="next"' not in link:
                break

            next_url = self._extract_next_url(link)
            if not next_url:
                break

            # Parse page from next URL to keep params in sync
            parsed = urlparse(next_url)
            qs = parse_qs(parsed.query)
            params["page"] = int(qs.get("page", [params["page"] + 1])[0])

        return results

    @staticmethod
    def _extract_next_url(link_header: str) -> str | None:
        for part in link_header.split(","):
            url_part, *rel_parts = part.strip().split(";")
            if any('rel="next"' in r for r in rel_parts):
                return url_part.strip().strip("<>")
        return None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_branches(self, owner: str, repo: str) -> list[str]:
        url = f"{_BASE}/repos/{owner}/{repo}/branches"
        data = self._paginate(url)
        return [b["name"] for b in data]

    def get_commits_for_branch(
        self,
        owner: str,
        repo: str,
        branch: str,
        author: str,
        since_iso: str,
        until_iso: str,
    ) -> list[dict]:
        url = f"{_BASE}/repos/{owner}/{repo}/commits"
        params = {
            "sha": branch,
            "author": author,
            "since": since_iso,
            "until": until_iso,
        }
        raw = self._paginate(url, params)
        commits = []
        for item in raw:
            commits.append(
                {
                    "sha": item["sha"],
                    "message": item["commit"]["message"],
                    "date": item["commit"]["author"]["date"],
                    "url": item["html_url"],
                }
            )
        return commits

    def get_prs(
        self, owner: str, repo: str, username: str, since_iso: str, until_iso: str
    ) -> list[dict]:
        """
        Return PRs created by `username` within the time window.
        Uses the pulls endpoint (works for private repos) and filters client-side.
        """
        from datetime import datetime as _dt
        since_dt = _dt.fromisoformat(since_iso.replace("Z", "+00:00"))
        until_dt = _dt.fromisoformat(until_iso.replace("Z", "+00:00"))

        url = f"{_BASE}/repos/{owner}/{repo}/pulls"
        # Fetch both open and closed/merged PRs
        prs: list[dict] = []
        for state in ("open", "closed"):
            raw = self._paginate(url, {"state": state, "sort": "created", "direction": "desc"})
            for item in raw:
                created = _dt.fromisoformat(item["created_at"].replace("Z", "+00:00"))
                # Stop paginating once PRs are older than our window
                if created < since_dt:
                    break
                if created > until_dt:
                    continue
                if item.get("user", {}).get("login", "").lower() != username.lower():
                    continue
                if item.get("base", {}).get("ref") == "dev":
                    continue
                merged_at = item.get("merged_at")
                pr_state = "merged" if merged_at else item["state"]
                prs.append({
                    "number": item["number"],
                    "title": item["title"],
                    "state": pr_state,
                    "created_at": item["created_at"],
                    "merged_at": merged_at,
                    "url": item["html_url"],
                })

        prs.sort(key=lambda p: p["created_at"])
        logger.info("Found %d PR(s) by %s in window", len(prs), username)
        return prs

    def window_iso(self, days_back: int = 1) -> tuple[str, str]:
        """Return (since_iso, until_iso) in UTC ISO8601 for the reporting window."""
        from datetime import timedelta
        now_local = datetime.now(self._tz)
        today_midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        since_local = today_midnight - timedelta(days=days_back)
        since_iso = since_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        until_iso = now_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return since_iso, until_iso

    def get_daily_commits(
        self, owner: str, repo: str, username: str, days_back: int = 1
    ) -> dict[str, list[dict]]:
        """
        Return commits authored by `username` over the last `days_back+1` days
        (yesterday midnight → now), grouped by branch.
        Each unique SHA appears under exactly one branch.
        """
        since_iso, until_iso = self.window_iso(days_back)
        logger.info("Fetching commits from %s to %s (UTC)", since_iso, until_iso)

        branches = self.get_branches(owner, repo)
        logger.info("Found %d branches to scan", len(branches))

        seen_shas: set[str] = set()
        result: dict[str, list[dict]] = {}

        for branch in branches:
            if branch == "dev":
                continue
            logger.debug("Scanning branch: %s", branch)
            commits = self.get_commits_for_branch(
                owner, repo, branch, username, since_iso, until_iso
            )
            new_commits = [c for c in commits if c["sha"] not in seen_shas]
            if new_commits:
                for c in new_commits:
                    seen_shas.add(c["sha"])
                result[branch] = new_commits
                logger.debug("  %d new commits on %s", len(new_commits), branch)

        logger.info(
            "Total unique commits today: %d across %d branches",
            len(seen_shas),
            len(result),
        )
        return result
