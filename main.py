from __future__ import annotations

import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytz

from config import Settings
from github.client import GitHubClient
from notifiers.slack import send_slack_dm
from report.generator import generate_report
from summarizer import generate_client_update

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )


def main() -> None:
    setup_logging()

    config = Settings()
    logger.info("Repos: %s | User: %s | TZ: %s", config.github_repos, config.github_username, config.report_timezone)

    tz = pytz.timezone(config.report_timezone)
    now = datetime.now(tz)
    yesterday = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    date_str = f"{yesterday.strftime('%-d')} – {now.strftime('%-d %B %Y')}"
    filename = f"{yesterday.strftime('%d-%b-%Y')}_to_{now.strftime('%d-%b-%Y')}.txt"

    client = GitHubClient(pat=config.github_pat, report_timezone=config.report_timezone)
    since_iso, until_iso = client.window_iso(days_back=1)

    data_by_repo: dict[str, dict] = {}
    for full_repo in config.repo_list:
        owner, repo = full_repo.split("/", 1)
        logger.info("── %s ──", full_repo)

        logger.info("  Fetching commits across all branches...")
        commits_by_branch = client.get_daily_commits(owner, repo, config.github_username, days_back=1)

        logger.info("  Fetching pull requests...")
        prs = client.get_prs(owner, repo, config.github_username, since_iso, until_iso)

        data_by_repo[full_repo] = {"commits": commits_by_branch, "prs": prs}

    report_text = generate_report(data_by_repo, date_str, config.report_timezone)

    print("\n" + report_text + "\n")

    Path("reports").mkdir(exist_ok=True)
    out = Path("reports") / filename
    out.write_text(report_text, encoding="utf-8")
    logger.info("Saved to %s", out)

    # ── Gemini client update ───────────────────────────────────────
    has_activity = any(
        r["commits"] or r["prs"] for r in data_by_repo.values()
    )
    if has_activity:
        client_update = generate_client_update(config.gemini_api_key, data_by_repo, date_str, config.report_timezone)

        divider = "\n" + "=" * 60 + "\n"
        combined = (
            f"CLIENT UPDATE — {date_str}\n"
            + "=" * 60 + "\n"
            + client_update
            + divider
            + divider.strip() + "\n"
            + report_text
        )

        print("\n" + combined + "\n")
        out.write_text(combined, encoding="utf-8")
        logger.info("Combined report saved to %s", out)

        # ── Slack DM ──────────────────────────────────────────────
        if config.slack_bot_token and config.slack_user_id:
            send_slack_dm(
                config.slack_bot_token,
                config.slack_user_id,
                client_update,
                report_text,
                date_str,
            )
        else:
            logger.info("Slack not configured — skipping DM.")
    else:
        logger.info("No activity — skipping Gemini summary.")


if __name__ == "__main__":
    main()
