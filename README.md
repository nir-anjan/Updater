# Git Activity Reporter

Fetches your daily GitHub activity (commits across all branches + pull requests) for one or more repositories, generates a client-friendly summary using Gemini AI, and sends it to you via Slack — formatted as bullet points with the raw technical report attached as a file.

Runs on demand or automatically every day at midnight via Render's cron job service.

---

## What it does

1. Fetches all commits you made yesterday and today across **every branch** in each configured repo (deduplicates commits that appear on multiple branches)
2. Fetches all pull requests you opened or merged in that window
3. Generates a plain-English client update using **Gemini 2.5 Flash** — bullet points grouped by day, no jargon
4. Saves a combined report to `reports/` as a `.txt` file
5. Sends you a **Slack DM** with:
   - A formatted Block Kit message (the client-friendly summary)
   - The full technical report attached as a `.txt` file

---

## Requirements

- Python 3.12+
- A GitHub Personal Access Token with `repo` read scope
- A Google Gemini API key
- A Slack app installed to your workspace with a bot token

---

## Setup

### 1. Clone and install

```bash
git clone <your-repo-url>
cd git-activity-reporter

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your values:

| Variable | Required | Description |
|----------|----------|-------------|
| `GITHUB_PAT` | ✅ | GitHub Personal Access Token (`repo` read scope) |
| `GITHUB_REPOS` | ✅ | Comma-separated repos in `owner/repo` format, e.g. `org/repo1,org/repo2` |
| `GITHUB_USERNAME` | ✅ | Your GitHub username (commits/PRs are filtered to this user) |
| `GEMINI_API_KEY` | ✅ | Google Gemini API key |
| `SLACK_BOT_TOKEN` | ✅ | Slack bot token (`xoxb-...`) |
| `SLACK_USER_ID` | ✅ | Your Slack user ID (the DM target) |
| `REPORT_TIMEZONE` | | Timezone for timestamps and scheduling. Default: `Asia/Kolkata` |

### 3. Run

```bash
python main.py
```

The report prints to the terminal, saves to `reports/`, and is sent to your Slack DM.

---

## GitHub PAT

1. Go to <https://github.com/settings/tokens> → Generate new token (classic)
2. Select the **`repo`** scope
3. Copy the token into `GITHUB_PAT`

---

## Slack Setup

1. Go to <https://api.slack.com/apps> → **Create New App** → From scratch
2. Name it (e.g. "Git Reporter"), select your workspace
3. Go to **OAuth & Permissions** → **Bot Token Scopes**, add:
   - `chat:write`
   - `im:write`
   - `files:write`
4. Click **Install to Workspace** → copy the **Bot User OAuth Token** into `SLACK_BOT_TOKEN`
5. To find your Slack user ID: click your name in Slack → **Profile** → ··· → **Copy member ID**

---

## Deploying to Render (runs automatically at midnight)

The repo includes a `render.yaml` that configures this as a Render Cron Job — no server management needed.

1. Push this repo to GitHub (`.env` is gitignored — never committed)
2. Go to [render.com](https://render.com) → **New** → **Cron Job** → connect your GitHub repo
3. Render detects `render.yaml` automatically
4. In the Render dashboard, add each environment variable manually under **Environment**
5. Click **Save** — it will run every day at **midnight IST** (18:30 UTC)

To test immediately without waiting for midnight: Render dashboard → your cron job → **Trigger Run**.

---

## Project structure

```
├── main.py              # Entry point — orchestrates the full flow
├── config.py            # Pydantic settings loaded from .env
├── summarizer.py        # Gemini AI client update generator
├── github/
│   └── client.py        # GitHub REST API: branches, commits, PRs
├── report/
│   └── generator.py     # Formats raw data as plain-text report
├── notifiers/
│   └── slack.py         # Slack DM sender (Block Kit + file upload)
├── reports/             # Generated report files (gitignored)
├── render.yaml          # Render cron job config
├── Dockerfile           # Docker image definition
├── docker-compose.yml   # Local Docker setup
└── .env.example         # Environment variable template
```

---

## Running with Docker locally

```bash
cp .env.example .env
# fill in .env

docker compose up
```
