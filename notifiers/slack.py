from __future__ import annotations

import logging
import re
import ssl

import certifi
from slack_sdk import WebClient

logger = logging.getLogger(__name__)


def _build_blocks(client_update: str) -> list[dict]:
    """Convert Gemini plain-text output into Slack Block Kit blocks."""
    blocks: list[dict] = []

    # Strip the header line "CLIENT UPDATE — ..." and divider
    lines = client_update.splitlines()
    body_lines: list[str] = []
    for line in lines:
        if line.startswith("CLIENT UPDATE —") or set(line.strip()) == {"="}:
            continue
        body_lines.append(line)

    current_day: str | None = None
    current_bullets: list[str] = []

    def flush_bullets() -> None:
        if current_bullets:
            text = "\n".join(f"• {b}" for b in current_bullets)
            blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": text}})
            current_bullets.clear()

    for line in body_lines:
        # Bold day heading: **11 June 2026**
        day_match = re.match(r"^\*\*(.+?)\*\*\s*$", line.strip())
        if day_match:
            flush_bullets()
            blocks.append({"type": "divider"})
            blocks.append({
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*{day_match.group(1)}*"},
            })
            current_day = day_match.group(1)
            continue

        # Bullet: starts with * or •
        bullet_match = re.match(r"^\s*[\*•]\s+(.+)$", line)
        if bullet_match:
            current_bullets.append(bullet_match.group(1).strip())
            continue

    flush_bullets()
    return blocks


def send_slack_dm(
    bot_token: str,
    user_id: str,
    client_update: str,
    raw_report: str,
    date_str: str,
) -> None:
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    client = WebClient(token=bot_token, ssl=ssl_context)

    # Open DM channel
    dm = client.conversations_open(users=user_id)
    channel_id = dm["channel"]["id"]

    # 1 — Send formatted client update as Block Kit message
    header_block = {
        "type": "header",
        "text": {"type": "plain_text", "text": f"Git Activity — {date_str}"},
    }
    blocks = [header_block] + _build_blocks(client_update)

    client.chat_postMessage(
        channel=channel_id,
        blocks=blocks,
        text=f"Git Activity — {date_str}",  # fallback for notifications
    )
    logger.info("Slack formatted message sent.")

    # 2 — Upload raw report as a text file
    filename = f"git-report-{date_str.replace(' ', '-').replace('–', 'to')}.txt"
    client.files_upload_v2(
        channel=channel_id,
        content=raw_report,
        filename=filename,
        title=f"Full Report — {date_str}",
    )
    logger.info("Slack file uploaded: %s", filename)
