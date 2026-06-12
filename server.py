from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

import httpx
import pytz
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from config import Settings
from runner import run_report

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

config = Settings()
scheduler = AsyncIOScheduler()

_last_run: dict[str, Any] = {"status": "never", "timestamp": None, "error": None}


async def _scheduled_run() -> None:
    logger.info("Scheduled daily report starting...")
    _last_run.update({"status": "running", "timestamp": datetime.now(pytz.utc).isoformat(), "error": None})
    try:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, lambda: run_report(config, days_back=1))
        _last_run["status"] = "success"
        logger.info("Scheduled daily report completed.")
    except Exception as exc:
        logger.exception("Scheduled daily report failed.")
        _last_run.update({"status": "failed", "error": str(exc)})


@asynccontextmanager
async def lifespan(app: FastAPI):
    # midnight IST = 18:30 UTC
    scheduler.add_job(_scheduled_run, "cron", hour=18, minute=30, timezone="UTC", id="daily_report")
    scheduler.start()
    logger.info("Scheduler started — daily report at 18:30 UTC (00:00 IST).")
    yield
    scheduler.shutdown()


app = FastAPI(lifespan=lifespan)


def _verify_slack_signature(signing_secret: str, body: bytes, timestamp: str, signature: str) -> bool:
    if abs(time.time() - float(timestamp)) > 300:
        return False
    sig_base = f"v0:{timestamp}:{body.decode()}"
    expected = "v0=" + hmac.new(signing_secret.encode(), sig_base.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


async def _run_and_respond(response_url: str, days_back: int) -> None:
    loop = asyncio.get_event_loop()
    try:
        client_update, _, date_str = await loop.run_in_executor(
            None, lambda: run_report(config, days_back=days_back)
        )
        text = f"*Git Activity — {date_str}*\n\n{client_update}" if client_update else f"No activity found for the last {days_back} day(s)."
    except Exception as exc:
        logger.exception("On-demand report failed.")
        text = f"Report failed: {exc}"

    async with httpx.AsyncClient() as http:
        await http.post(response_url, json={"text": text, "response_type": "in_channel"})


@app.get("/health")
async def health():
    return {"status": "ok", "last_run": _last_run}


@app.post("/slack/commands")
async def slack_commands(
    request: Request,
    background_tasks: BackgroundTasks,
    x_slack_request_timestamp: str = Header(default=None),
    x_slack_signature: str = Header(default=None),
):
    body = await request.body()

    if config.slack_signing_secret:
        if not x_slack_request_timestamp or not x_slack_signature:
            raise HTTPException(status_code=401, detail="Missing Slack headers")
        if not _verify_slack_signature(
            config.slack_signing_secret, body, x_slack_request_timestamp, x_slack_signature
        ):
            raise HTTPException(status_code=401, detail="Invalid signature")

    form = await request.form()
    text = (form.get("text") or "").strip().lower()
    response_url = str(form.get("response_url", ""))

    # /updater repos
    if text == "repos":
        return JSONResponse({
            "text": f"Tracked repos: `{config.github_repos}`",
            "response_type": "in_channel",
        })

    # /updater last <N>
    days_back = 1
    if text.startswith("last "):
        parts = text.split()
        if len(parts) == 2 and parts[1].isdigit():
            days_back = min(int(parts[1]), 30)  # cap at 30 days

    # /updater  or  /updater run  or  /updater last N
    label = "last day" if days_back == 1 else f"last {days_back} days"
    background_tasks.add_task(_run_and_respond, response_url, days_back)
    return JSONResponse({"text": f"Running report for {label}...", "response_type": "in_channel"})
