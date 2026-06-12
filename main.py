from __future__ import annotations

import logging
import sys

from config import Settings
from runner import run_report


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
    logger = logging.getLogger(__name__)
    logger.info("Repos: %s | User: %s | TZ: %s", config.github_repos, config.github_username, config.report_timezone)
    run_report(config, days_back=1)


if __name__ == "__main__":
    main()
