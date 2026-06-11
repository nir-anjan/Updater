from __future__ import annotations

from datetime import datetime, timezone

import pytz


def generate_report(
    data_by_repo: dict[str, dict],   # repo -> {"commits": {...}, "prs": [...]}
    date_str: str,
    report_timezone: str = "Asia/Kolkata",
) -> str:
    tz = pytz.timezone(report_timezone)

    total_commits = sum(
        sum(len(v) for v in r["commits"].values()) for r in data_by_repo.values()
    )
    total_prs = sum(len(r["prs"]) for r in data_by_repo.values())
    total_branches = sum(len(r["commits"]) for r in data_by_repo.values())

    lines: list[str] = []
    lines.append(f"Git Activity Report — {date_str}")
    lines.append("=" * 60)
    lines.append("")
    lines.append(f"Repos          : {len(data_by_repo)}")
    lines.append(f"Total Commits  : {total_commits}")
    lines.append(f"Active Branches: {total_branches}")
    lines.append(f"Pull Requests  : {total_prs}")

    for repo, repo_data in data_by_repo.items():
        commits_by_branch: dict[str, list[dict]] = repo_data["commits"]
        prs: list[dict] = repo_data["prs"]

        lines.append("")
        lines.append("=" * 60)
        lines.append(f"REPO: {repo}")
        lines.append("=" * 60)

        if not commits_by_branch and not prs:
            lines.append("")
            lines.append("  No activity in this window.")
            continue

        # ── Commits ───────────────────────────────────────────────
        if commits_by_branch:
            repo_commits = sum(len(v) for v in commits_by_branch.values())
            lines.append("")
            lines.append(f"COMMITS  ({repo_commits} total, {len(commits_by_branch)} branch{'es' if len(commits_by_branch) != 1 else ''})")
            lines.append("─" * 60)

            all_dts = [
                _parse_dt(c["date"], tz)
                for commits in commits_by_branch.values()
                for c in commits
            ]
            if all_dts:
                lines.append(f"  First: {min(all_dts).strftime('%-d %b, %I:%M %p')}  |  Last: {max(all_dts).strftime('%-d %b, %I:%M %p')}")

            sorted_branches = sorted(commits_by_branch.items(), key=lambda x: len(x[1]), reverse=True)
            for branch, commits in sorted_branches:
                lines.append("")
                lines.append(f"  Branch: {branch} ({len(commits)} commit{'s' if len(commits) != 1 else ''})")
                for commit in commits:
                    short_sha = commit["sha"][:7]
                    msg_lines = commit["message"].strip().splitlines()
                    ts = _parse_dt(commit["date"], tz).strftime("%-d %b, %I:%M %p")
                    lines.append(f"    * {short_sha} — {msg_lines[0]}  [{ts}]")
                    for extra in msg_lines[1:]:
                        if extra.strip():
                            lines.append(f"               {extra.strip()}")
                    lines.append(f"      {commit['url']}")

        # ── Pull Requests ─────────────────────────────────────────
        if prs:
            lines.append("")
            lines.append(f"PULL REQUESTS  ({len(prs)} total)")
            lines.append("─" * 60)
            lines.append("")
            for pr in prs:
                ts = _parse_dt(pr["created_at"], tz).strftime("%-d %b, %I:%M %p")
                state_label = pr["state"].upper()
                lines.append(f"  #{pr['number']} — {pr['title']}")
                lines.append(f"  State: {state_label} | Opened: {ts}")
                if pr.get("merged_at"):
                    merged_ts = _parse_dt(pr["merged_at"], tz).strftime("%-d %b, %I:%M %p")
                    lines.append(f"  Merged: {merged_ts}")
                lines.append(f"  {pr['url']}")
                lines.append("")

    return "\n".join(lines)


def _parse_dt(iso_str: str, tz: pytz.BaseTzInfo) -> datetime:
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz)
