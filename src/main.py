from __future__ import annotations

import asyncio
import logging
import sys
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from .approval_manager import ApprovalManager
from .config import Config
from .models import ApprovalState, HookInput, HookOutput, PreToolUseDecision, ToolMode
from .rules import classify_tool
from .telegram_client import TelegramClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s  %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

# Module-level references set during lifespan.
config: Config
telegram: TelegramClient
approval_mgr: ApprovalManager


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    global config, telegram, approval_mgr

    config = Config.load()
    telegram = TelegramClient(config)
    await telegram.initialize()
    approval_mgr = ApprovalManager(config, telegram)

    logger.info("Claude Remote server ready")
    yield

    await telegram.shutdown()
    logger.info("Claude Remote server stopped")


app = FastAPI(title="Claude Remote", lifespan=lifespan)


# ── Phase 1 endpoints ────────────────────────────────────────────────


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/test-notify")
async def test_notify() -> dict[str, str]:
    """Send a test notification to Telegram."""
    msg_id = await telegram.send_notification(
        "\U0001f514 <b>Test Notification</b>\n\nClaude Remote is connected!"
    )
    if msg_id:
        return {"status": "sent", "message_id": str(msg_id)}
    return {"status": "failed"}


# ── Phase 2 endpoints ────────────────────────────────────────────────


@app.post("/test-buttons")
async def test_buttons() -> dict[str, str]:
    """Send a test message with inline Approve/Reject buttons."""
    request_id = uuid.uuid4().hex[:12]
    msg_id = await telegram.send_approval_request(
        "\U0001f9ea <b>Test Approval</b>\n\nTap a button to test the webhook flow.",
        request_id,
    )
    if msg_id:
        return {"status": "sent", "message_id": str(msg_id), "request_id": request_id}
    return {"status": "failed"}


@app.post("/telegram-webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict[str, str]:
    """Receive Telegram button callbacks via webhook."""

    if x_telegram_bot_api_secret_token != config.telegram.webhook_secret:
        logger.warning("Rejected webhook: invalid secret token")
        raise HTTPException(status_code=403, detail="Invalid secret token")

    body = await request.json()
    update = telegram.parse_update(body)

    if not update:
        return {"status": "ignored"}

    if update.callback_query:
        data = update.callback_query.data or ""
        callback_id = update.callback_query.id

        if ":" not in data:
            await telegram.answer_callback(callback_id, "Unknown action")
            return {"status": "ignored"}

        action, request_id = data.split(":", 1)
        approved = action == "approve"

        found = await approval_mgr.resolve(request_id, approved, callback_id)
        if not found:
            await telegram.answer_callback(callback_id, "Request expired or unknown")

        label = "Approved" if approved else "Rejected"
        logger.info("Telegram callback: %s request %s", label, request_id)
        return {"status": label.lower()}

    return {"status": "no_callback"}


# ── PreToolUse hook (kept for direct HTTP hook usage) ─────────────────


@app.post("/hook/pre-tool-use")
async def hook_pre_tool_use(request: Request) -> JSONResponse:
    """Handle Claude Code PreToolUse hook (command or HTTP).

    Checks config.yaml rules:
      * visibility — fire-and-forget Telegram notification, return allow
      * approval   — send Telegram buttons, block until tap, return decision
    """
    body = await request.json()
    hook_input = HookInput(**body)

    session_short = hook_input.session_id[:8] if hook_input.session_id else "?"
    logger.info(
        "PreToolUse  tool=%s  session=%s",
        hook_input.tool_name,
        session_short,
    )

    mode = classify_tool(
        hook_input.tool_name,
        hook_input.tool_input,
        hook_input.cwd,
        config.rules,
    )

    if mode == ToolMode.VISIBILITY:
        asyncio.create_task(
            approval_mgr.send_visibility_notification(
                hook_input.tool_name,
                hook_input.tool_input,
                hook_input.cwd,
            )
        )
        output = HookOutput(
            hookSpecificOutput=PreToolUseDecision(
                permissionDecision="allow",
                permissionDecisionReason="Visibility-only — auto-approved",
            )
        )
        return JSONResponse(content=output.model_dump())

    logger.info("Requesting Telegram approval for %s", hook_input.tool_name)
    decision = await approval_mgr.request_approval(
        hook_input.tool_name,
        hook_input.tool_input,
        hook_input.cwd,
        hook_input.session_id,
    )

    if decision == ApprovalState.APPROVED:
        output = HookOutput(
            hookSpecificOutput=PreToolUseDecision(
                permissionDecision="allow",
                permissionDecisionReason="Approved via Telegram",
            )
        )
    else:
        reason = (
            "Timed out — auto-rejected"
            if decision == ApprovalState.TIMED_OUT
            else "Rejected via Telegram"
        )
        output = HookOutput(
            hookSpecificOutput=PreToolUseDecision(
                permissionDecision="deny",
                permissionDecisionReason=reason,
            )
        )

    return JSONResponse(content=output.model_dump())


# ── Visibility-only notify endpoint (async PreToolUse hook) ──────────


@app.post("/hook/notify")
async def hook_notify(request: Request) -> dict[str, str]:
    """Fire-and-forget visibility notification from async PreToolUse hook."""
    if not config.visibility_notifications:
        return {"status": "skipped"}

    body = await request.json()
    hook_input = HookInput(**body)

    logger.info("Notify  tool=%s", hook_input.tool_name)

    asyncio.create_task(
        approval_mgr.send_visibility_notification(
            hook_input.tool_name,
            hook_input.tool_input,
            hook_input.cwd,
        )
    )
    return {"status": "notified"}


# ── PermissionRequest hook endpoint ──────────────────────────────────


@app.post("/hook/permission-request")
async def hook_permission_request(request: Request) -> JSONResponse:
    """Handle Claude Code PermissionRequest hook.

    Replaces Claude Code's built-in approval dialog with Telegram
    inline buttons.  Blocks until the user taps or timeout.
    """
    body = await request.json()
    hook_input = HookInput(**body)

    session_short = hook_input.session_id[:8] if hook_input.session_id else "?"
    logger.info(
        "PermissionRequest  tool=%s  session=%s",
        hook_input.tool_name,
        session_short,
    )

    decision = await approval_mgr.request_approval(
        hook_input.tool_name,
        hook_input.tool_input,
        hook_input.cwd,
        hook_input.session_id,
    )

    if decision == ApprovalState.APPROVED:
        result: dict[str, Any] = {
            "hookSpecificOutput": {
                "hookEventName": "PermissionRequest",
                "decision": {"behavior": "allow"},
            }
        }
    else:
        result = {
            "hookSpecificOutput": {
                "hookEventName": "PermissionRequest",
                "decision": {"behavior": "deny"},
            }
        }

    return JSONResponse(content=result)
