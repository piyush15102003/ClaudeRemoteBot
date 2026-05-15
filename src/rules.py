from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from .config import RulesConfig
from .models import ToolMode

logger = logging.getLogger(__name__)


def _build_match_strings(tool_name: str, tool_input: dict[str, Any]) -> list[str]:
    """Return a list of strings to test against approval patterns.

    The first element is always ``"ToolName <args>"`` (the composite string).
    Additional elements are the raw command / file-path so that anchored
    patterns like ``^rm\\s`` work without the tool-name prefix.
    """
    strings: list[str] = []

    if tool_name == "Bash":
        cmd = tool_input.get("command", "")
        strings.append(f"{tool_name} {cmd}")
        strings.append(cmd)
    elif tool_name in ("Write", "Read", "Edit"):
        fp = tool_input.get("file_path", "")
        strings.append(f"{tool_name} {fp}")
        strings.append(fp)
        if tool_name == "Edit":
            old = tool_input.get("old_string", "")
            new = tool_input.get("new_string", "")
            strings.append(f"{tool_name} {fp} {old} {new}")
    elif tool_name in ("Glob", "Grep"):
        pattern = tool_input.get("pattern", "")
        path = tool_input.get("path", "")
        strings.append(f"{tool_name} {pattern} {path}")
    else:
        summary = str(tool_input)
        strings.append(f"{tool_name} {summary}")

    return strings


def _is_outside_cwd(tool_input: dict[str, Any], cwd: str) -> bool:
    """Return True when a file operation targets a path outside *cwd*."""
    file_path = tool_input.get("file_path", "")
    if not file_path or not cwd:
        return False
    try:
        fp = Path(file_path).resolve()
        wd = Path(cwd).resolve()
        fp.relative_to(wd)
        return False
    except ValueError:
        return True
    except Exception:
        return False


def classify_tool(
    tool_name: str,
    tool_input: dict[str, Any],
    cwd: str,
    rules: RulesConfig,
) -> ToolMode:
    """Decide whether a tool call needs approval or is visibility-only."""

    # File operations outside the working directory always need approval.
    if _is_outside_cwd(tool_input, cwd):
        logger.info("Tool accesses path outside cwd — requiring approval")
        return ToolMode.APPROVAL

    match_strings = _build_match_strings(tool_name, tool_input)

    for pattern in rules.approval_required:
        try:
            compiled = re.compile(pattern, re.IGNORECASE)
        except re.error:
            logger.warning("Invalid regex in approval_required: %s", pattern)
            continue
        for s in match_strings:
            if compiled.search(s):
                logger.info("Matched approval pattern %r on %r", pattern, s)
                return ToolMode.APPROVAL

    return ToolMode.VISIBILITY
