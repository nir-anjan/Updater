# Daily Git Activity Reporter

Sends a daily summary of your GitHub commits (grouped by branch) to Slack and/or email at 7 PM.

---

## Quick Start

### 1. Install dependencies

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
```

Edit `.env` with your values (see [Configuration](#configuration) below).

### 3. Test immediately

```bash
python main.py --run-now
```

This runs the report right now (for today's commits so far) without waiting for 7 PM.

### 4. Start the scheduler

```bash
python main.py
```

The process will log the next scheduled run time and fire daily at `REPORT_HOUR:REPORT_MINUTE` in `REPORT_TIMEZONE`.

---

## Configuration

All settings are loaded from environment variables or a `.env` file.

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `GITHUB_PAT` | ✅ | — | GitHub Personal Access Token (`repo` read scope) |
| `GITHUB_REPO` | ✅ | — | Repository in `owner/repo` format |
| `GITHUB_USERNAME` | ✅ | — | GitHub username whose commits to track |
| `REPORT_HOUR` | | `19` | Hour to send report (24h clock) |
| `REPORT_MINUTE` | | `0` | Minute to send report |
| `REPORT_TIMEZONE` | | `Asia/Kolkata` | [TZ database name](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones) |
| `SLACK_WEBHOOK_URL` | ⚠️ | — | Slack Incoming Webhook URL |
| `SLACK_BOT_TOKEN` | ⚠️ | — | Slack bot token (alternative to webhook) |
| `SLACK_CHANNEL` | ⚠️ | — | Slack channel (required with bot token) |
| `SMTP_HOST` | ⚠️ | — | SMTP server hostname |
| `SMTP_PORT` | | `587` | SMTP port (TLS) |
| `SMTP_USERNAME` | ⚠️ | — | SMTP login username |
| `SMTP_PASSWORD` | ⚠️ | — | SMTP password / app password |
| `EMAIL_FROM` | ⚠️ | — | Sender address |
| `EMAIL_TO` | ⚠️ | — | Recipient(s), comma-separated |

⚠️ At least one complete notifier must be configured (Slack webhook **or** bot token+channel, **and/or** all SMTP+email fields).

### GitHub PAT

Create a token at <https://github.com/settings/tokens> with **Contents: Read** scope (classic token) or `contents:read` (fine-grained).

### Slack Setup

**Option A — Incoming Webhook (simplest):**
1. Go to <https://api.slack.com/apps> → Create App → Incoming Webhooks
2. Copy the webhook URL into `SLACK_WEBHOOK_URL`

**Option B — Bot Token:**
1. Create a Slack app with `chat:write` scope
2. Install to workspace, copy the `xoxb-...` token into `SLACK_BOT_TOKEN`
3. Set `SLACK_CHANNEL` to the channel name or ID

### Gmail App Password

If using Gmail, generate an App Password at <https://myaccount.google.com/apppasswords> (requires 2FA enabled).

---

## Docker

```bash
cp .env.example .env
# edit .env

docker compose up -d
docker compose logs -f
```

The container restarts automatically unless explicitly stopped.

---

## Report Format

```
Daily Git Activity Report — June 10, 2026

Total Commits: 12
Active Branches: 3

Branch: dev (7 commits)

  * a59f218 — Add promo management API with bulk CSV upload  [09:12 AM]
    https://github.com/owner/repo/commit/a59f218...
  * b7d2c11 — Fix simulation week calculation  [11:45 AM]
    ...

Branch: feature/promo-upload (3 commits)
  ...

Summary:
  * 12 commits across 3 branches
  * Most active branch: dev
  * First commit: 09:12 AM
  * Last commit: 06:43 PM
```

---

## How It Works

1. At the scheduled time, the service fetches all branches in the configured repo.
2. For each branch, it queries the GitHub API for commits by `GITHUB_USERNAME` between midnight and now.
3. Cross-branch duplicates are deduplicated — each commit SHA appears under exactly one branch.
4. The report is formatted and delivered to all configured notifiers.
5. If no commits are found, a brief "no activity" message is sent instead.

Rate limits and pagination are handled automatically; the service sleeps when the GitHub API rate limit is nearly exhausted.
