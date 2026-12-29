"""Start the server: python -m app"""

from __future__ import annotations

import json
import logging.config
import os

import uvicorn

from . import __version__, config


def logging_config() -> dict:
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
        "handlers": {
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "filename": str(config.LOG_DIR / "server.log"),
                "maxBytes": 2_000_000,
                "backupCount": 3,
                "encoding": "utf-8",
                "formatter": "plain",
            }
        },
        "root": {"level": "INFO", "handlers": ["file"]},
        "loggers": {"uvicorn.access": {"level": "WARNING"}, "fontTools": {"level": "WARNING"}},
    }


def main() -> None:
    config.ensure_dirs()
    logging.config.dictConfig(logging_config())
    from .main import app

    server = uvicorn.Server(
        uvicorn.Config(app, host=config.HOST, port=config.PORT, log_config=None, timeout_graceful_shutdown=5)
    )
    app.state.server = server
    config.PID_FILE.write_text(json.dumps({"pid": os.getpid(), "port": config.PORT, "version": __version__}))
    try:
        server.run()
    finally:
        config.PID_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
