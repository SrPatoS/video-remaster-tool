from __future__ import annotations

import sys

from config import ensure_directories, setup_logging
from gui import run_app


def main() -> int:
    ensure_directories()
    logger = setup_logging()
    logger.info("Iniciando AI Video Remaster")
    return run_app(logger)


if __name__ == "__main__":
    sys.exit(main())

