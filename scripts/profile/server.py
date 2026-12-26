"""Публичные данные профиля без доступа к сессии, контактам и сообщениям."""

import asyncio
import json
import time
from contextlib import suppress
from pathlib import Path

import aiohttp
from aiohttp import web

from ..theme import stylesheet
from .avatar import fetch_avatar

FEED = Path("/run/vvevop-profile/status.json")
THEME = Path("/var/cache/vvevop-profile/theme.css")
HEADERS = {"Cache-Control": "no-store, no-transform", "X-Content-Type-Options": "nosniff"}
HEARTBEAT = 15
MAX_STREAMS = 256
PHOTO_TTL = 180
PLACEHOLDER = b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<text x="50" y="69" fill="#b9bbff" font-family="serif" text-anchor="middle" font-size="54">V</text></svg>'''


def read_status(path, now):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if now < data["owner_until"] <= now + 125 and data.get("revision"):
            state = data["status"]
            if not (now < data["until"] <= now + 75 and state in ("online", "recent", "offline")):
                state = "unknown"
            return state, data["revision"]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return "unknown", None


class PublicProfile:
    def __init__(self, feed=FEED, theme=THEME):
        self.avatar = None
        self.photo_until = 0
        self.theme = theme
        self.saved_theme = False
        self.feed = feed
        self.status = "unknown"
        self.revision = None
        self.refresh = asyncio.Event()
        self.listeners = set()
        self.payload = b""
        self.publish()

    def publish(self):
        data = {"status": self.status, "avatar": None}
        if self.avatar:
            data.update(avatar=self.avatar.digest, theme=self.avatar.theme)
        payload = json.dumps(data, separators=(",", ":")).encode()
        if self.payload != payload:
            self.payload = payload
            for listener in self.listeners:
                listener.set()

    def save_theme(self):
        # Это ускоряет первый кадр. Сбой диска не блокирует обновления в браузере.
        if self.saved_theme == (self.avatar.digest if self.avatar else None):
            return
        try:
            if self.avatar:
                tmp = self.theme.with_suffix(".tmp")
                tmp.write_text(stylesheet(self.avatar.theme), encoding="utf-8")
                tmp.chmod(0o640)
                tmp.replace(self.theme)
                self.saved_theme = self.avatar.digest
            else:
                self.theme.unlink(missing_ok=True)
                self.saved_theme = None
        except OSError:
            pass

    def check(self):
        self.status, revision = read_status(self.feed, time.time())
        if not revision or time.monotonic() >= self.photo_until:
            self.avatar = None
        if self.revision != revision:
            self.revision = revision
            self.refresh.set()
        self.publish()
        self.save_theme()

    async def check_status(self):
        while True:
            self.check()
            await asyncio.sleep(0.5)

    async def refresh_once(self, session, force):
        revision = self.revision
        if not revision:
            return
        result = await fetch_avatar(session, self.avatar, force)
        # За время загрузки владелец мог удалить фото или сменить имя.
        self.check()
        if self.revision == revision:
            self.avatar = result
            self.photo_until = time.monotonic() + PHOTO_TTL
            self.publish()
            self.save_theme()

    async def check_avatar(self):
        timeout = aiohttp.ClientTimeout(total=12)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            retry = 5
            while True:
                changed = self.refresh.is_set()
                self.refresh.clear()
                delay = 60
                if self.revision:
                    old = self.avatar
                    try:
                        await self.refresh_once(session, changed)
                        # Публичная страница иногда обновляется чуть позже MTProto.
                        if changed and old and self.avatar and old.digest == self.avatar.digest:
                            delay = 5
                        retry = 5
                    except (aiohttp.ClientError, OSError, ValueError, asyncio.TimeoutError) as exc:
                        print("Public avatar unavailable:", type(exc).__name__, flush=True)
                        delay = retry
                        retry = min(300, retry * 2)
                try:
                    await asyncio.wait_for(self.refresh.wait(), delay)
                except asyncio.TimeoutError:
                    pass

    async def snapshot(self, request):
        return web.Response(body=self.payload, content_type="application/json", headers=HEADERS)

    async def image(self, request):
        digest = request.match_info.get("digest")
        if digest and (not self.avatar or digest != self.avatar.digest):
            raise web.HTTPNotFound(headers=HEADERS)
        if not self.avatar:
            return web.Response(body=PLACEHOLDER, content_type="image/svg+xml", headers=HEADERS)
        return web.Response(body=self.avatar.jpg, content_type="image/jpeg",
                            headers={**HEADERS, "ETag": f'"{self.avatar.digest}"'})

    async def events(self, request):
        if len(self.listeners) >= MAX_STREAMS:
            raise web.HTTPServiceUnavailable(headers={**HEADERS, "Retry-After": "15"})
        response = web.StreamResponse(headers={**HEADERS, "Content-Type": "text/event-stream"})
        listener = asyncio.Event()
        self.listeners.add(listener)
        try:
            await response.prepare(request)
            while True:
                listener.clear()
                try:
                    await asyncio.wait_for(response.write(b"data: " + self.payload + b"\n\n"), 8)
                except (ConnectionError, asyncio.TimeoutError):
                    break
                try:
                    await asyncio.wait_for(listener.wait(), HEARTBEAT)
                except asyncio.TimeoutError:
                    pass
        finally:
            self.listeners.discard(listener)
        return response


def create_app(profile):
    app = web.Application(client_max_size=1024)
    app.router.add_get("/api/profile", profile.snapshot)
    app.router.add_get("/api/profile/events", profile.events, allow_head=False)
    app.router.add_get(r"/api/profile/avatar/{digest:[0-9a-f]{64}}.jpg", profile.image)
    app.router.add_get("/img/avatar.jpg", profile.image)
    return app


async def main():
    profile = PublicProfile()
    profile.check()
    runner = web.AppRunner(create_app(profile), access_log=None, handler_cancellation=True,
                           shutdown_timeout=2)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 18475).start()
        await asyncio.gather(profile.check_status(), profile.check_avatar())
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        asyncio.run(main())
