from __future__ import annotations

import logging
from typing import Any, Optional

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update

from .config import Config

logger = logging.getLogger(__name__)


class TelegramClient:
    """Thin wrapper around python-telegram-bot for sending messages and
    parsing webhook updates.  Only the Bot object is used — no
    Application/Updater needed because FastAPI handles the HTTP layer."""

    def __init__(self, config: Config) -> None:
        self._config = config
        self._bot: Optional[Bot] = None

    async def initialize(self) -> None:
        if self._config.telegram.bot_token:
            self._bot = Bot(token=self._config.telegram.bot_token)
            await self._bot.initialize()
            logger.info("Telegram bot initialized")
        else:
            logger.warning("No bot token — Telegram client disabled")

    async def shutdown(self) -> None:
        if self._bot:
            await self._bot.shutdown()
            logger.info("Telegram bot shut down")

    @property
    def chat_id(self) -> str:
        return self._config.telegram.chat_id

    async def send_notification(self, text: str) -> Optional[int]:
        """Send a plain HTML message.  Returns the Telegram message_id."""
        if not self._bot:
            logger.error("Bot not initialized, cannot send message")
            return None
        try:
            msg = await self._bot.send_message(
                chat_id=self.chat_id,
                text=text,
                parse_mode="HTML",
            )
            return msg.message_id
        except Exception:
            logger.exception("Failed to send Telegram notification")
            return None

    async def send_approval_request(
        self, text: str, request_id: str
    ) -> Optional[int]:
        """Send a message with Approve / Reject inline buttons."""
        if not self._bot:
            logger.error("Bot not initialized, cannot send approval request")
            return None
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        text="\u2705 Approve",
                        callback_data=f"approve:{request_id}",
                    ),
                    InlineKeyboardButton(
                        text="\u274c Reject",
                        callback_data=f"reject:{request_id}",
                    ),
                ]
            ]
        )
        try:
            msg = await self._bot.send_message(
                chat_id=self.chat_id,
                text=text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
            return msg.message_id
        except Exception:
            logger.exception("Failed to send Telegram approval request")
            return None

    async def update_message(self, message_id: int, text: str) -> None:
        """Edit an existing message (e.g. to show the approval result)."""
        if not self._bot:
            return
        try:
            await self._bot.edit_message_text(
                chat_id=self.chat_id,
                message_id=message_id,
                text=text,
                parse_mode="HTML",
            )
        except Exception:
            logger.exception("Failed to update Telegram message")

    async def answer_callback(self, callback_query_id: str, text: str) -> None:
        """Acknowledge a callback query so Telegram stops showing a spinner."""
        if not self._bot:
            return
        try:
            await self._bot.answer_callback_query(
                callback_query_id=callback_query_id,
                text=text,
            )
        except Exception:
            logger.exception("Failed to answer callback query")

    def parse_update(self, data: dict[str, Any]) -> Optional[Update]:
        """Deserialise a raw Telegram webhook JSON dict into an Update."""
        if not self._bot:
            return None
        try:
            return Update.de_json(data, self._bot)
        except Exception:
            logger.exception("Failed to parse Telegram update")
            return None
