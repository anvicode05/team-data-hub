"""Logging set-up: one JSON object per line on stdout.

Cloud consoles (Azure Log Analytics, GCP Cloud Logging, AWS CloudWatch) collect stdout
automatically, and JSON lines let you filter by field, e.g. provider="finnhub" AND level="ERROR".
"""
import json
import logging
import sys


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "severity": record.levelname,  # Google Cloud Logging reads this to colour/filter levels
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Anything passed as logger.info("...", extra={"fields": {...}}) is merged in.
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    logging.getLogger("httpx").setLevel("WARNING")  # httpx logs full URLs, which contain API keys
