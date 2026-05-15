from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class ToolMode(str, Enum):
    """Whether a tool call requires approval or is visibility-only."""

    APPROVAL = "approval"
    VISIBILITY = "visibility"


class HookInput(BaseModel):
    """JSON body from a Claude Code PreToolUse HTTP hook request."""

    session_id: str = ""
    cwd: str = ""
    hook_event_name: str = ""
    tool_name: str = ""
    tool_input: dict[str, Any] = Field(default_factory=dict)
    tool_use_id: str = ""
    permission_mode: str = ""
    transcript_path: str = ""

    model_config = {"extra": "allow"}


class PreToolUseDecision(BaseModel):
    """The hookSpecificOutput block returned to Claude Code."""

    hookEventName: str = "PreToolUse"
    permissionDecision: str = "allow"  # allow | deny | ask | defer
    permissionDecisionReason: str = ""
    additionalContext: Optional[str] = None


class HookOutput(BaseModel):
    """Top-level JSON returned to Claude Code from the HTTP hook."""

    hookSpecificOutput: PreToolUseDecision


class ApprovalState(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    TIMED_OUT = "timed_out"


class PendingApproval(BaseModel):
    """Internal tracker for a pending Telegram approval request."""

    request_id: str
    tool_name: str
    tool_input: dict[str, Any]
    cwd: str
    session_id: str
    message_id: Optional[int] = None
