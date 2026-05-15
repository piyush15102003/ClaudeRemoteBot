from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any, Optional

from .config import Config
from .models import ApprovalState, PendingApproval
from .telegram_client import TelegramClient

logger = logging.getLogger(__name__)


def _truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def _escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def format_tool_notification(
    tool_name: str,
    tool_input: dict[str, Any],
    cwd: str,
    max_len: int = 500,
) -> str:
    """Build an HTML-formatted summary of a tool call for Telegram."""
    lines: list[str] = [f"<b>Tool:</b> <code>{_escape_html(tool_name)}</code>"]

    if tool_name == "Bash":
        cmd = tool_input.get("command", "")
        lines.append(
            f"<b>Command:</b>\n<code>{_escape_html(_truncate(cmd, max_len))}</code>"
        )
    elif tool_name in ("Write", "Read"):
        fp = tool_input.get("file_path", "")
        lines.append(f"<b>File:</b> <code>{_escape_html(fp)}</code>")
        if tool_name == "Write":
            content = tool_input.get("content", "")
            lines.append(
                f"<b>Content:</b>\n<code>{_escape_html(_truncate(content, max_len))}</code>"
            )
    elif tool_name == "Edit":
        fp = tool_input.get("file_path", "")
        old = tool_input.get("old_string", "")
        new = tool_input.get("new_string", "")
        lines.append(f"<b>File:</b> <code>{_escape_html(fp)}</code>")
        lines.append(
            f"<b>Old:</b>\n<code>{_escape_html(_truncate(old, 200))}</code>"
        )
        lines.append(
            f"<b>New:</b>\n<code>{_escape_html(_truncate(new, 200))}</code>"
        )
    elif tool_name in ("Glob", "Grep"):
        pattern = tool_input.get("pattern", "")
        path = tool_input.get("path", "")
        lines.append(f"<b>Pattern:</b> <code>{_escape_html(pattern)}</code>")
        if path:
            lines.append(f"<b>Path:</b> <code>{_escape_html(path)}</code>")
    else:
        summary = str(tool_input)
        lines.append(
            f"<b>Input:</b>\n<code>{_escape_html(_truncate(summary, max_len))}</code>"
        )

    lines.append(f"<b>Dir:</b> <code>{_escape_html(cwd)}</code>")
    return "\n".join(lines)


class ApprovalManager:
    """Manages async approval requests via Telegram inline buttons.

    Visibility notifications are fire-and-forget.  Approval requests block
    the calling coroutine on an ``asyncio.Event`` until the user taps a
    button on Telegram (or the request times out).
    """

    def __init__(self, config: Config, telegram: TelegramClient) -> None:
        self._config = config
        self._telegram = telegram
        self._pending: dict[str, PendingApproval] = {}
        self._events: dict[str, asyncio.Event] = {}
        self._decisions: dict[str, ApprovalState] = {}

    async def send_visibility_notification(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        cwd: str,
    ) -> None:
        """Fire-and-forget notification for visibility-mode tools."""
        text = (
            "\U0001f441 <b>Claude Code Activity</b>\n\n"
            + format_tool_notification(
                tool_name, tool_input, cwd, self._config.settings.message_max_length
            )
        )
        await self._telegram.send_notification(text)

    async def request_approval(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        cwd: str,
        session_id: str,
    ) -> ApprovalState:
        """Send approval request to Telegram and block until decision or timeout."""
        request_id = uuid.uuid4().hex[:12]
        event = asyncio.Event()

        pending = PendingApproval(
            request_id=request_id,
            tool_name=tool_name,
            tool_input=tool_input,
            cwd=cwd,
            session_id=session_id,
        )

        self._pending[request_id] = pending
        self._events[request_id] = event
        self._decisions[request_id] = ApprovalState.PENDING

        text = (
            "\u26a0\ufe0f <b>Approval Required</b>\n\n"
            + format_tool_notification(
                tool_name, tool_input, cwd, self._config.settings.message_max_length
            )
        )

        message_id = await self._telegram.send_approval_request(text, request_id)
        if message_id:
            pending.message_id = message_id

        timeout = self._config.settings.approval_timeout_seconds
        try:
            await asyncio.wait_for(event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            self._decisions[request_id] = ApprovalState.TIMED_OUT
            if pending.message_id:
                await self._telegram.update_message(
                    pending.message_id,
                    text + "\n\n\u23f0 <b>Timed out \u2014 auto-rejected</b>",
                )
            logger.warning("Approval request %s timed out", request_id)

        decision = self._decisions.pop(request_id, ApprovalState.TIMED_OUT)
        self._pending.pop(request_id, None)
        self._events.pop(request_id, None)

        return decision

    async def resolve(
        self, request_id: str, approved: bool, callback_query_id: str
    ) -> bool:
        """Resolve a pending approval from a Telegram button tap.

        Returns ``True`` if the request was found and resolved.
        """
        if request_id not in self._events:
            logger.warning("Unknown or expired approval request: %s", request_id)
            return False

        decision = ApprovalState.APPROVED if approved else ApprovalState.REJECTED
        self._decisions[request_id] = decision

        pending = self._pending.get(request_id)
        if pending and pending.message_id:
            emoji = "\u2705" if approved else "\u274c"
            label = "Approved" if approved else "Rejected"
            original_text = (
                "\u26a0\ufe0f <b>Approval Required</b>\n\n"
                + format_tool_notification(
                    pending.tool_name,
                    pending.tool_input,
                    pending.cwd,
                    self._config.settings.message_max_length,
                )
            )
            await self._telegram.update_message(
                pending.message_id,
                original_text + f"\n\n{emoji} <b>{label}</b>",
            )

        await self._telegram.answer_callback(
            callback_query_id,
            "Approved" if approved else "Rejected",
        )

        self._events[request_id].set()
        return True
