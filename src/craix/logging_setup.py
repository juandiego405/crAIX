"""Configuracion de logs: consola + archivo por ejecucion + buffer para la interfaz."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
DATEFMT = "%Y-%m-%d %H:%M:%S"


def setup_console_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger("craix")
    if root.handlers:
        return
    root.setLevel(level)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(FORMAT, DATEFMT))
    root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name if name.startswith("craix") else f"craix.{name}")


class CallbackHandler(logging.Handler):
    """Envia cada mensaje de log a una funcion (se usa para mostrar el log en la interfaz)."""

    def __init__(self, callback: Callable[[str, str], None]):
        super().__init__(level=logging.INFO)
        self.callback = callback

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.callback(record.levelname, record.getMessage())
        except Exception:  # pragma: no cover - nunca romper el pipeline por un log
            pass


def add_file_handler(log_file: Path) -> logging.Handler:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setFormatter(logging.Formatter(FORMAT, DATEFMT))
    logging.getLogger("craix").addHandler(handler)
    return handler


def remove_handler(handler: logging.Handler) -> None:
    logging.getLogger("craix").removeHandler(handler)
    handler.close()
