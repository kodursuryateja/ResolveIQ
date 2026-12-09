"""Importing this package registers every allowlisted tool exactly once."""

from . import github, health, knowledge  # noqa: F401
from .base import (
    ToolContext,
    ToolExecutionError,
    ToolPermissionError,
    ToolResult,
    ToolSpec,
    registry,
)

__all__ = [
    "registry",
    "ToolSpec",
    "ToolContext",
    "ToolResult",
    "ToolExecutionError",
    "ToolPermissionError",
]
