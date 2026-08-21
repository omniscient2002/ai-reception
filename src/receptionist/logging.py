import logging
import re
from typing import Any

import structlog
from structlog.types import EventDict, WrappedLogger

from receptionist.telemetry import current_trace_id

_SENSITIVE_KEYS = re.compile(r"(?i)(secret|token|password|authorization|api_key)")
_E164_PHONE = re.compile(r"^\+?[1-9]\d{1,14}$")
_ALLOWLIST = {"caller_phone_masked"}

def _redact_dict(d: dict[str, Any]) -> dict[str, Any]:
    redacted = {}
    for k, v in d.items():
        if k in _ALLOWLIST:
            redacted[k] = v
            continue
        
        if _SENSITIVE_KEYS.search(k):
            redacted[k] = "***"
        elif isinstance(v, str) and _E164_PHONE.match(v):
            redacted[k] = f"***{v[-4:]}" if len(v) >= 4 else "***"
        elif isinstance(v, dict):
            redacted[k] = _redact_dict(v)
        elif isinstance(v, list):
            redacted[k] = [_redact_dict(i) if isinstance(i, dict) else i for i in v]
        else:
            redacted[k] = v
    return redacted

def redact_processor(
    logger: WrappedLogger, method_name: str, event_dict: EventDict
) -> EventDict:
    return _redact_dict(event_dict)  # type: ignore

def trace_context_processor(
    logger: WrappedLogger, method_name: str, event_dict: EventDict
) -> EventDict:
    trace_id = current_trace_id()
    if trace_id:
        event_dict.setdefault("trace_id", trace_id)
    return event_dict

def setup_logging(log_level: str = "INFO") -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            trace_context_processor,
            redact_processor,
            structlog.processors.JSONRenderer()
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(level=log_level)

def get_logger() -> structlog.stdlib.BoundLogger:
    return structlog.get_logger()  # type: ignore[no-any-return]

def bind_context(**kw: Any) -> None:
    structlog.contextvars.bind_contextvars(**kw)

def clear_context() -> None:
    structlog.contextvars.clear_contextvars()
