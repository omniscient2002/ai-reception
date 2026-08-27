"""Domain error taxonomy for the front-office conversation engine."""

from __future__ import annotations


class FrontOfficeError(Exception):
    """Base class for front-office domain errors."""

    code: str = "FRONT_OFFICE_ERROR"


class IllegalTransition(FrontOfficeError):
    code = "ILLEGAL_TRANSITION"


class UnknownTool(FrontOfficeError):
    code = "UNKNOWN_TOOL"


class UnauthorizedTool(FrontOfficeError):
    code = "UNAUTHORIZED_TOOL"


class InvalidToolArguments(FrontOfficeError):
    code = "INVALID_TOOL_ARGUMENTS"


class ToolTimeout(FrontOfficeError):
    code = "TOOL_TIMEOUT"


class AmbiguousCaller(FrontOfficeError):
    code = "AMBIGUOUS_CALLER"
