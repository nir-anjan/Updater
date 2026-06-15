from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytz
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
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

_SCHEDULE_FILE = Path("schedule.json")
_DEFAULT_SCHEDULE = {"hour": 0, "minute": 0}  # midnight IST


def _load_schedule() -> dict:
    if _SCHEDULE_FILE.exists():
        try:
            return json.loads(_SCHEDULE_FILE.read_text())
        except Exception:
            pass
    return _DEFAULT_SCHEDULE


def _save_schedule(hour: int, minute: int) -> None:
    _SCHEDULE_FILE.write_text(json.dumps({"hour": hour, "minute": minute}))


def _ist_to_utc(hour: int, minute: int) -> tuple[int, int]:
    """Convert IST (UTC+5:30) hour:minute to UTC hour:minute."""
    total_minutes = hour * 60 + minute - 330  # subtract 5h30m
    total_minutes %= 1440  # wrap around 24h
    return total_minutes // 60, total_minutes % 60


def _fmt_ist(hour: int, minute: int) -> str:
    period = "AM" if hour < 12 else "PM"
    h = hour % 12 or 12
    return f"{h:02d}:{minute:02d} {period} IST"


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
    sched = _load_schedule()
    utc_h, utc_m = _ist_to_utc(sched["hour"], sched["minute"])
    scheduler.add_job(_scheduled_run, "cron", hour=utc_h, minute=utc_m, timezone="UTC", id="daily_report")
    scheduler.start()
    logger.info("Scheduler started — daily report at %s (%02d:%02d UTC).", _fmt_ist(sched["hour"], sched["minute"]), utc_h, utc_m)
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

    if response_url:
        async with httpx.AsyncClient() as http:
            await http.post(response_url, json={"text": text, "response_type": "in_channel"})


# ── REST endpoints ────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "last_run": _last_run}


@app.get("/info")
async def info():
    """Returns tracked repos, GitHub account, and current schedule."""
    sched = _load_schedule()
    return {
        "github_username": config.github_username,
        "repos": config.repo_list,
        "schedule": _fmt_ist(sched["hour"], sched["minute"]),
    }


@app.get("/schedule")
async def get_schedule():
    """Returns the current scheduled run time."""
    sched = _load_schedule()
    return {"schedule": _fmt_ist(sched["hour"], sched["minute"])}


@app.post("/schedule")
async def set_schedule(time: str = Query(..., description="Time in HH:MM (24h) IST, e.g. 23:00")):
    """Update the daily report schedule. Time must be in HH:MM 24h IST format."""
    try:
        parts = time.split(":")
        if len(parts) != 2:
            raise ValueError
        hour, minute = int(parts[0]), int(parts[1])
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid time format. Use HH:MM in 24h IST, e.g. 23:00")

    utc_h, utc_m = _ist_to_utc(hour, minute)
    scheduler.reschedule_job("daily_report", trigger="cron", hour=utc_h, minute=utc_m, timezone="UTC")
    _save_schedule(hour, minute)
    logger.info("Schedule updated to %s (%02d:%02d UTC).", _fmt_ist(hour, minute), utc_h, utc_m)
    return {"message": f"Daily report rescheduled to {_fmt_ist(hour, minute)}"}


# ── Slack slash command handler ───────────────────────────────────────────────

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
        sched = _load_schedule()
        return JSONResponse({
            "text": (
                f"*Repos:* `{config.github_repos}`\n"
                f"*GitHub account:* `{config.github_username}`\n"
                f"*Daily schedule:* {_fmt_ist(sched['hour'], sched['minute'])}"
            ),
            "response_type": "in_channel",
        })

    # /updater schedule — show current schedule
    if text == "schedule":
        sched = _load_schedule()
        return JSONResponse({
            "text": f"Daily report is scheduled at {_fmt_ist(sched['hour'], sched['minute'])}",
            "response_type": "in_channel",
        })

    # /updater schedule HH:MM — update schedule
    if text.startswith("schedule "):
        new_time = text.split(" ", 1)[1].strip()
        try:
            parts = new_time.split(":")
            hour, minute = int(parts[0]), int(parts[1])
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError
        except (ValueError, IndexError):
            return JSONResponse({
                "text": "Invalid time. Use `schedule HH:MM` in 24h IST format, e.g. `schedule 23:00`",
                "response_type": "in_channel",
            })
        utc_h, utc_m = _ist_to_utc(hour, minute)
        scheduler.reschedule_job("daily_report", trigger="cron", hour=utc_h, minute=utc_m, timezone="UTC")
        _save_schedule(hour, minute)
        logger.info("Schedule updated via Slack to %s (%02d:%02d UTC).", _fmt_ist(hour, minute), utc_h, utc_m)
        return JSONResponse({
            "text": f"Daily report rescheduled to {_fmt_ist(hour, minute)}",
            "response_type": "in_channel",
        })

    # /updater last <N>
    days_back = 1
    if text.startswith("last "):
        parts = text.split()
        if len(parts) == 2 and parts[1].isdigit():
            days_back = min(int(parts[1]), 30)

    # /updater  or  /updater run  or  /updater last N
    label = "last day" if days_back == 1 else f"last {days_back} days"
    background_tasks.add_task(_run_and_respond, response_url, days_back)
    return JSONResponse({"text": f"Running report for {label}...", "response_type": "in_channel"})
