import logging
import traceback
from typing import Any
from app.services.security.pii_redactor import redact_pii


def _redact_arg(arg: Any) -> Any:
    if isinstance(arg, str):
        return redact_pii(arg)
    if isinstance(arg, BaseException):
        return f"{type(arg).__name__}: {redact_pii(str(arg))}"
    if isinstance(arg, dict):
        return {k: _redact_arg(v) for k, v in arg.items()}
    if isinstance(arg, (list, tuple)):
        items = [_redact_arg(v) for v in arg]
        return tuple(items) if isinstance(arg, tuple) else items
    return arg


class PIIRedactionFilter(logging.Filter):
    """Sanitizes log records, arguments, and exception tracebacks before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args:
            if (
                record.name == "uvicorn.access"
                and isinstance(record.args, tuple)
                and len(record.args) == 5
            ):
                # Uvicorn AccessFormatter unpacks a 5-tuple from record.args;
                # preserve its arity while redacting every element.
                record.args = tuple(_redact_arg(a) for a in record.args)
            else:
                try:
                    record.msg = redact_pii(record.getMessage())
                    record.args = ()
                except Exception:
                    if isinstance(record.msg, str):
                        record.msg = redact_pii(record.msg)
                    if isinstance(record.args, tuple):
                        record.args = tuple(_redact_arg(a) for a in record.args)
                    elif isinstance(record.args, dict):
                        record.args = {k: _redact_arg(v) for k, v in record.args.items()}
                    else:
                        record.args = _redact_arg(record.args)
        elif isinstance(record.msg, str):
            record.msg = redact_pii(record.msg)
        if record.exc_info and not record.exc_text:
            rendered = "".join(traceback.format_exception(*record.exc_info)).rstrip("\r\n")
            record.exc_text = redact_pii(rendered)
        elif record.exc_text:
            record.exc_text = redact_pii(record.exc_text)
        return True


class RedactingFormatter(logging.Formatter):
    """Wraps a log formatter to guarantee formatted exceptions and messages have PII redacted."""

    def __init__(self, wrapped_formatter: logging.Formatter):
        super().__init__()
        self.wrapped_formatter = wrapped_formatter
        self._fmt = getattr(wrapped_formatter, "_fmt", self._fmt)
        self.datefmt = wrapped_formatter.datefmt

    def formatException(self, ei) -> str:
        formatted = self.wrapped_formatter.formatException(ei)
        return redact_pii(formatted) or formatted

    def format(self, record: logging.LogRecord) -> str:
        rendered = self.wrapped_formatter.format(record)
        return redact_pii(rendered) or rendered


def install_log_redaction() -> None:
    """Attaches PIIRedactionFilter and RedactingFormatter to sentinel and root loggers."""
    pii_filter = PIIRedactionFilter()
    for logger_name in (
        "",
        "sentinel",
        "sentinel.app",
        "sentinel.audit",
        "sentinel.screening",
        "sentinel.retention",
        "sentinel.crypto",
        "sentinel.ocr",
        "sentinel.qr",
        "sentinel.preprocessor",
        "sentinel.forensics",
        "uvicorn.error",
        "uvicorn.access",
    ):
        target = logging.getLogger(logger_name)
        if not any(isinstance(f, PIIRedactionFilter) for f in target.filters):
            target.addFilter(pii_filter)
        for handler in target.handlers:
            if not any(isinstance(f, PIIRedactionFilter) for f in handler.filters):
                handler.addFilter(pii_filter)
            if not isinstance(handler.formatter, RedactingFormatter):
                formatter = handler.formatter or logging.Formatter(
                    "%(levelname)s:%(name)s:%(message)s"
                )
                handler.setFormatter(RedactingFormatter(formatter))
