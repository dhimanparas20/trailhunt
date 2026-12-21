"""Log formatters: colourised text for dev, JSON lines for production.

Chosen via ``LOG_FORMAT`` (text|json, default json outside DEBUG).
Never log secrets or PII beyond ids (BACKEND.md 13): redaction stays a
responsibility of the call sites; these formatters only shape records.
"""

import datetime
import json
import logging


class TextFormatter(logging.Formatter):
    """Compact single-line human format."""

    def format(self, record: logging.LogRecord) -> str:
        parts = [record.levelname, record.name]
        if getattr(record, "context", None):
            parts.append(str(record.context))
        parts.append(record.getMessage())
        message = " ".join(parts)
        if record.exc_info:
            message = f"{message} :: {self.formatException(record.exc_info)}"
        return message


class JsonFormatter(logging.Formatter):
    """Single JSON object per line (grep/jq friendly)."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.datetime.now(datetime.UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if getattr(record, "context", None):
            payload["context"] = str(record.context)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)
