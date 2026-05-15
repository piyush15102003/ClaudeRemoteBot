from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

_project_root = Path(__file__).resolve().parent.parent
load_dotenv(_project_root / ".env")


def mask_secret(value: str) -> str:
    """Mask all but last 4 characters of a secret."""
    if len(value) <= 4:
        return "****"
    return "*" * (len(value) - 4) + value[-4:]


class TelegramSettings(BaseModel):
    bot_token: str = ""
    chat_id: str = ""
    webhook_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(32))

    @classmethod
    def from_env(cls) -> TelegramSettings:
        token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
        webhook_secret = os.getenv(
            "TELEGRAM_WEBHOOK_SECRET", secrets.token_urlsafe(32)
        )
        if token:
            logger.info("Telegram bot token loaded (****%s)", token[-4:])
        else:
            logger.warning("TELEGRAM_BOT_TOKEN not set")
        if chat_id:
            logger.info("Telegram chat ID: %s", chat_id)
        else:
            logger.warning("TELEGRAM_CHAT_ID not set")
        return cls(bot_token=token, chat_id=chat_id, webhook_secret=webhook_secret)


class RulesConfig(BaseModel):
    approval_required: list[str] = Field(default_factory=list)
    visibility_only: list[str] = Field(default_factory=lambda: [".*"])


class AppSettings(BaseModel):
    approval_timeout_seconds: int = 300
    message_max_length: int = 500


class Config(BaseModel):
    telegram: TelegramSettings = Field(default_factory=TelegramSettings)
    rules: RulesConfig = Field(default_factory=RulesConfig)
    settings: AppSettings = Field(default_factory=AppSettings)
    visibility_notifications: bool = False
    ngrok_api_url: str = "http://localhost:4040"

    @classmethod
    def load(cls) -> Config:
        telegram = TelegramSettings.from_env()
        ngrok_api_url = os.getenv("NGROK_API_URL", "http://localhost:4040")

        config_path = _project_root / "config.yaml"
        rules = RulesConfig()
        app_settings = AppSettings()

        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
            if "approval_required" in raw:
                rules.approval_required = raw["approval_required"]
            if "visibility_only" in raw:
                rules.visibility_only = raw["visibility_only"]
            if "settings" in raw:
                app_settings = AppSettings(**raw["settings"])
            logger.info("Loaded config from %s", config_path)
        else:
            logger.warning("config.yaml not found at %s, using defaults", config_path)

        visibility_notifications = bool(raw.get("visibility_notifications", False)) if config_path.exists() else False

        return cls(
            telegram=telegram,
            rules=rules,
            settings=app_settings,
            visibility_notifications=visibility_notifications,
            ngrok_api_url=ngrok_api_url,
        )
