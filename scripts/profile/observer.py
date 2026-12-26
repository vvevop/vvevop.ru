"""Подписка на статус владельца. В этом процессе нет HTTP-сервера."""

import asyncio
import json
import logging
import os
import secrets
import time
from pathlib import Path

from telethon import errors, events, functions, types

from .telegram_client import STATE, USERNAME, new_client

FEED = Path("/run/vvevop-profile/status.json")
CHECK_INTERVAL = 30
FRESHNESS = 70
OWNER_TTL = 120


def presence(status, now):
    """Приблизительное «был недавно» Telegram может означать несколько дней."""
    deadline = now + FRESHNESS
    if isinstance(status, types.UserStatusOnline):
        until = status.expires.timestamp()
        if until > now:
            return "online", min(deadline, until)
    if isinstance(status, types.UserStatusOffline):
        until = status.was_online.timestamp() + 300
        if until > now:
            return "recent", min(deadline, until)
        return "offline", deadline
    return "unknown", deadline


def owns_name(user):
    if getattr(user, "deleted", False) or getattr(user, "bot", False):
        return False
    names = [getattr(user, "username", None)]
    names.extend(item.username for item in getattr(user, "usernames", None) or [] if item.active)
    return any(name and name.lower() == USERNAME for name in names)


class Feed:
    def __init__(self, path=FEED):
        self.path = path
        self.verified = False
        self.owner_until = 0
        self.photo_id = None
        self.revision = None
        self.deadline = 0

    def account(self, user, force_photo=False):
        self.verified = owns_name(user)
        self.owner_until = time.time() + OWNER_TTL if self.verified else 0
        photo_id = getattr(user.photo, "photo_id", None)
        if force_photo or photo_id != self.photo_id or self.revision is None:
            self.photo_id = photo_id
            # Веб-процессу нужно знать только о смене фото.
            self.revision = secrets.token_hex(8)
        self.publish(user.status)

    def publish(self, status=None):
        state, self.deadline = presence(status if self.verified else None, time.time())
        payload = {"status": state, "until": self.deadline,
                   "owner_until": self.owner_until if self.verified else 0,
                   "revision": self.revision}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.chmod(0o640)
        tmp.replace(self.path)


async def observe(feed):
    owner_id = int((STATE / "owner.id").read_text())
    client = new_client()
    refresh = asyncio.Event()
    sequence = 0
    force_photo = False

    @client.on(events.Raw((types.UpdateUserStatus, types.UpdateUser, types.UpdateUserName)))
    async def on_update(event):
        nonlocal sequence, force_photo
        if event.user_id != owner_id:
            return
        sequence += 1
        if isinstance(event, types.UpdateUserStatus):
            feed.publish(event.status)
        else:
            if isinstance(event, types.UpdateUserName) and not owns_name(event):
                feed.verified = False
                feed.publish()
            force_photo = True
            refresh.set()

    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise RuntimeError("Authorization required")
        user = await client.get_entity(USERNAME)
        if not isinstance(user, types.User) or user.id != owner_id or user.is_self:
            feed.verified = False
            raise RuntimeError("Owner mismatch")
        peer = types.InputUser(user.id, user.access_hash)
        feed.account(user)
        print("Profile observer connected", flush=True)
        while client.is_connected():
            delay = min(CHECK_INTERVAL, max(1, feed.deadline - time.time() + 0.1))
            try:
                await asyncio.wait_for(refresh.wait(), delay)
            except asyncio.TimeoutError:
                pass
            refresh.clear()
            before = sequence
            user, = await asyncio.wait_for(client(functions.users.GetUsersRequest([peer])), 15)
            if not isinstance(user, types.User) or user.id != owner_id:
                feed.verified = False
                raise RuntimeError("Profile unavailable")
            if before == sequence:
                feed.account(user, force_photo)
                force_photo = False
            else:
                # Свежий push мог прийти, пока запрос был в пути.
                refresh.set()
    finally:
        feed.publish()
        await client.disconnect()


async def main():
    feed = Feed()
    while True:
        delay = 30
        try:
            await observe(feed)
        except errors.FloodWaitError as exc:
            delay = max(delay, exc.seconds + 2)
            print("Telegram requested backoff", flush=True)
        except Exception as exc:
            print("Observer unavailable:", type(exc).__name__, flush=True)
            if isinstance(exc, (errors.UnauthorizedError, RuntimeError)):
                delay = 300
        await asyncio.sleep(delay)


if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    asyncio.run(main())
