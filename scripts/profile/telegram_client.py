"""Telegram-сессия доступна только локальной службе наблюдения."""

import json
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import SQLiteSession

STATE = Path("/var/lib/vvevop-profile")
APP = Path("/etc/vvevop/profile/app.json")
USERNAME = "vvevop"


def new_client():
    app = json.loads(APP.read_text())
    session = SQLiteSession(str(STATE / "observer"))
    session.save_entities = False
    return TelegramClient(
        session, app["api_id"], app["api_hash"],
        device_model="vvevop.me profile", system_version="Linux",
        app_version="1.0", flood_sleep_threshold=0, request_retries=1,
        connection_retries=2, timeout=10,
    )
