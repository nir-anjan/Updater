from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path

import pytz

from config import Settings
from github.client import GitHubClient
from notifiers.slack import send_slack_dm
from report.generator import generate_report
from summarizer import generate_client_update

logger = logging.getLogger(__name__)


def run_report(config: Settings, days_back: int = 1) -> tuple[str, str, str]:
    """
    Fetch GitHub activity, generate report and Gemini client update, send Slack DM.
    Returns (client_update, report_text, date_str).
    """
    tz = pytz.timezone(config.report_timezone)
    now = datetime.now(tz)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days_back)
    date_str = f"{start.strftime('%-d')} – {now.strftime('%-d %B %Y')}"
    filename = f"{start.strftime('%d-%b-%Y')}_to_{now.strftime('%d-%b-%Y')}.txt"

    client = GitHubClient(pat=config.github_pat, report_timezone=config.report_timezone)
    since_iso, until_iso = client.window_iso(days_back=days_back)

    data_by_repo: dict[str, dict] = {}
    for full_repo in config.repo_list:
        owner, repo = full_repo.split("/", 1)
        logger.info("── %s ──", full_repo)
        commits_by_branch = client.get_daily_commits(owner, repo, config.github_username, days_back=days_back)
        prs = client.get_prs(owner, repo, config.github_username, since_iso, until_iso)
        data_by_repo[full_repo] = {"commits": commits_by_branch, "prs": prs}

    report_text = generate_report(data_by_repo, date_str, config.report_timezone)
    has_activity = any(r["commits"] or r["prs"] for r in data_by_repo.values())

    client_update = ""
    if has_activity:
        client_update = generate_client_update(
            config.gemini_api_key, data_by_repo, date_str, config.report_timezone
        )

        Path("reports").mkdir(exist_ok=True)
        combined = (
            f"CLIENT UPDATE — {date_str}\n"
            + "=" * 60 + "\n"
            + client_update
            + "\n" + "=" * 60 + "\n"
            + report_text
        )
        (Path("reports") / filename).write_text(combined, encoding="utf-8")
        logger.info("Report saved to reports/%s", filename)

        if config.slack_bot_token and config.slack_user_id:
            send_slack_dm(
                config.slack_bot_token, config.slack_user_id,
                client_update, report_text, date_str,
            )
    else:
        logger.info("No activity — skipping Gemini summary.")

    return client_update, report_text, date_str
