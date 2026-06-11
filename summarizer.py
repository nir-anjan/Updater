from __future__ import annotations

import logging

from google import genai

logger = logging.getLogger(__name__)

_MODEL = "gemini-2.5-flash"

_PROMPT_TEMPLATE = """\
You are a technical project manager writing a concise progress update for a client.

Below is a developer's git activity for {date_str} across the following repositories: {repos}.

The reporting window covers these days: {days}. Include a section for each day, even if there was no activity.

Rules:
- Separate updates by day using the format "10 June 2026" as the heading.
- Under each day, write flat bullet points only — no sub-points, no nested lists, no bold headings within a day.
- Each bullet point should be as long as the change warrants — simple changes get one sentence, significant or complex changes can use two. Do not pad short points and do not cut long ones short.
- Start each bullet directly with the action verb — "Implemented X", "Resolved Y", "Updated Z", "Added X", "Fixed Y". Never use "we" or "I".
- Focus on WHAT was done and WHY it matters to the client — not HOW.
- Do not mention branch names, commit hashes, PR numbers, or technical jargon.
- Use past tense.
- If a day has no activity, write "No updates." as the only item under that day's heading.

--- GIT ACTIVITY ---
{activity}
--- END ---

Write the client update now:"""


def build_activity_summary(data_by_repo: dict[str, dict], report_timezone: str = "Asia/Kolkata") -> str:
    import pytz
    from datetime import datetime, timezone as _tz
    tz = pytz.timezone(report_timezone)

    def fmt_date(iso_str: str) -> str:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(tz)
        return dt.strftime("%-d %B %Y")

    lines = []
    for repo, repo_data in data_by_repo.items():
        lines.append(f"\nRepository: {repo}")
        commits_by_branch = repo_data["commits"]
        if commits_by_branch:
            for branch, commits in commits_by_branch.items():
                for c in commits:
                    day = fmt_date(c["date"])
                    lines.append(f"  [{day}] {c['message'].strip()}")
        prs = repo_data["prs"]
        if prs:
            for pr in prs:
                day = fmt_date(pr["created_at"])
                lines.append(f"  [{day}] PR: {pr['title']} [{pr['state']}]")
        if not commits_by_branch and not prs:
            lines.append("  No activity.")
    return "\n".join(lines)


def generate_client_update(
    api_key: str,
    data_by_repo: dict[str, dict],
    date_str: str,
    report_timezone: str = "Asia/Kolkata",
) -> str:
    client = genai.Client(api_key=api_key)

    repos = ", ".join(data_by_repo.keys())
    activity = build_activity_summary(data_by_repo, report_timezone)

    # Build explicit day list from the window so Gemini always includes both days.
    import pytz
    from datetime import datetime, timedelta, timezone as _tz
    tz = pytz.timezone(report_timezone)
    now = datetime.now(tz)
    yesterday = (now - timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
    days = f"{yesterday.strftime('%-d %B %Y')}, {now.strftime('%-d %B %Y')}"

    prompt = _PROMPT_TEMPLATE.format(date_str=date_str, repos=repos, activity=activity, days=days)

    logger.info("Sending activity to Gemini (%s) for client summary...", _MODEL)
    for attempt in range(1, 5):
        try:
            response = client.models.generate_content(model=_MODEL, contents=prompt)
            summary = response.text.strip()
            logger.info("Gemini summary received (%d chars).", len(summary))
            return summary
        except Exception as exc:
            if attempt == 4:
                raise
            wait = attempt * 5
            logger.warning("Gemini attempt %d failed (%s). Retrying in %ds...", attempt, exc.__class__.__name__, wait)
            import time; time.sleep(wait)
