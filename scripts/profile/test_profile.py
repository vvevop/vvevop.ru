"""Локальные проверки без Telegram, внешней сети и пользовательской сессии."""

import asyncio
import hashlib
import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from telethon import types

from . import avatar, observer, server


def instant(ts):
    return datetime.fromtimestamp(ts, timezone.utc)


def profile_page(url):
    photo = f'<img class="tgme_page_photo_image" src="{url}">' if url else ""
    return f'<a href="tg://resolve?domain=vvevop">{photo}</a><div>@vvevop</div>'


def jpeg(color):
    out = BytesIO()
    Image.new("RGB", (95, 95), color).save(out, "JPEG", comment=b"private metadata")
    return out.getvalue()


class PresenceTests(unittest.TestCase):
    def test_exact_status_and_boundaries(self):
        now = 1700000000
        online = types.UserStatusOnline(instant(now + 12))
        offline = types.UserStatusOffline(instant(now - 299))
        self.assertEqual(observer.presence(online, now), ("online", now + 12))
        self.assertEqual(observer.presence(online, now + 12)[0], "unknown")
        self.assertEqual(observer.presence(offline, now), ("recent", now + 1))
        self.assertEqual(observer.presence(offline, now + 1)[0], "offline")
        self.assertEqual(observer.presence(types.UserStatusOnline(instant(now + 600)), now)[1],
                         now + observer.FRESHNESS)

    def test_hidden_time_is_not_recent(self):
        for value in (None, types.UserStatusRecently(), types.UserStatusLastWeek(),
                      types.UserStatusLastMonth(), types.UserStatusEmpty()):
            self.assertEqual(observer.presence(value, time.time())[0], "unknown")

    def test_public_page(self):
        url = "https://cdn4.telesco.pe/file/temporary.jpg"
        self.assertEqual(avatar.public_photo_url(profile_page(url)), url)
        self.assertIsNone(avatar.public_photo_url(profile_page(None)))
        for target in ("https://cdn4.telesco.pe.example/file/x", "http://cdn4.telesco.pe/file/x",
                       "https://127.0.0.1/file/x", "https://cdn4.telesco.pe@localhost/file/x"):
            with self.assertRaises(ValueError):
                avatar.public_photo_url(profile_page(target))
        with self.assertRaises(ValueError):
            avatar.public_photo_url("<title>not a profile</title>")
        with self.assertRaises(OSError):
            avatar.normalize(b"not a jpeg")


class ProfileTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        self.feed = observer.Feed(path / "status.json")
        self.profile = server.PublicProfile(self.feed.path, path / "theme.css")
        self.client = TestClient(TestServer(server.create_app(self.profile),
                                            handler_cancellation=True))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.user = types.User(123, username="vvevop", status=types.UserStatusOnline(
            instant(time.time() + 60)))

    def verify_owner(self):
        self.feed.account(self.user)
        self.profile.check()

    async def photo(self, color):
        url = "https://cdn4.telesco.pe/file/photo" if color else None
        responses = [profile_page(url).encode()]
        if color:
            responses.append(jpeg(color))
        with patch.object(avatar, "download", side_effect=responses):
            await self.profile.refresh_once(None, True)

    async def snapshot(self):
        async with self.client.get("/api/profile") as res:
            self.assertIn("no-store", res.headers["Cache-Control"])
            return await res.json()

    async def test_missing_stale_and_unverified_owner(self):
        for content in ("", "[]", "{", '{"status":"online"}'):
            self.feed.path.write_text(content)
            self.profile.check()
            with patch.object(server, "fetch_avatar") as request:
                await self.profile.refresh_once(None, True)
                request.assert_not_called()
            self.assertEqual(await self.snapshot(), {"status": "unknown", "avatar": None})
        self.verify_owner()
        self.assertEqual(server.read_status(self.feed.path, time.time() + 75),
                         ("unknown", self.feed.revision))
        self.assertEqual(server.read_status(self.feed.path, time.time() + 125),
                         ("unknown", None))
        await self.photo("blue")
        self.user.username = "other"
        self.verify_owner()
        self.assertEqual(await self.snapshot(), {"status": "unknown", "avatar": None})
        self.assertFalse(self.profile.theme.exists())

    async def test_race_during_photo_download(self):
        self.verify_owner()

        async def change_owner(*args):
            self.user.username = "other"
            self.feed.account(self.user)
            return avatar.Avatar("unused", b"private", "unused", {})

        with patch.object(server, "fetch_avatar", change_owner):
            await self.profile.refresh_once(None, True)
        self.assertIsNone(self.profile.avatar)
        self.assertEqual(await self.snapshot(), {"status": "unknown", "avatar": None})

    async def test_telegram_events_are_filtered_and_pushed_before_poll(self):
        state = self.feed.path.parent
        (state / "owner.id").write_text(str(self.user.id))
        self.user.access_hash = 42
        connected = asyncio.Event()

        class FakeTelegram:
            def on(self, raw):
                def register(callback):
                    self.dispatch = callback
                    return callback
                return register

            async def connect(self):
                pass

            async def disconnect(self):
                pass

            async def is_user_authorized(self):
                return True

            async def get_entity(client, username):
                return self.user

            def is_connected(self):
                connected.set()
                return True

        fake = FakeTelegram()
        with patch.object(observer, "STATE", state), patch.object(observer, "new_client", return_value=fake):
            task = asyncio.create_task(observer.observe(self.feed))
            try:
                await asyncio.wait_for(connected.wait(), 2)
                self.profile.check()
                self.assertEqual(self.profile.status, "online")
                offline = types.UserStatusOffline(instant(time.time()))
                await fake.dispatch(types.UpdateUserStatus(454, offline))
                self.profile.check()
                self.assertEqual(self.profile.status, "online")
                await fake.dispatch(types.UpdateUserStatus(self.user.id, offline))
                self.profile.check()
                self.assertEqual(self.profile.status, "recent")
                await fake.dispatch(types.UpdateUserName(self.user.id, "", "", []))
                self.profile.check()
                self.assertEqual(self.profile.status, "unknown")
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_image_theme_deletion_and_expiry(self):
        self.verify_owner()
        await self.photo("red")
        old = await self.snapshot()
        self.assertEqual(set(old), {"status", "theme", "avatar"})
        self.assertEqual(set(old["theme"]), {"night", "deep", "frost", "mist", "lamp"})
        path = f"/api/profile/avatar/{old['avatar']}.jpg"
        for url in (path, "/img/avatar.jpg?rev=123"):
            async with self.client.get(url) as res:
                data = await res.read()
                self.assertEqual(hashlib.sha256(data).hexdigest(), old["avatar"])
                self.assertEqual(res.headers["ETag"], f'"{old["avatar"]}"')
                self.assertNotIn(b"private metadata", data)
                self.assertIn("no-store", res.headers["Cache-Control"])
        await self.photo("blue")
        new = await self.snapshot()
        self.assertNotEqual(old["avatar"], new["avatar"])
        self.assertNotEqual(old["theme"], new["theme"])
        self.assertIn(new["theme"]["lamp"], self.profile.theme.read_text())
        self.assertEqual((await self.client.get(path)).status, 404)
        await self.photo(None)
        self.assertEqual(await self.snapshot(), {"status": "online", "avatar": None})
        self.assertEqual((await self.client.get("/img/avatar.jpg")).content_type, "image/svg+xml")
        await self.photo("green")
        self.profile.photo_until = time.monotonic() - 1
        self.profile.check()
        self.assertIsNone(self.profile.avatar)

    async def test_stream_and_heartbeat(self):
        self.verify_owner()
        with patch.object(server, "HEARTBEAT", 0.1):
            async with self.client.get("/api/profile/events") as res:
                self.assertEqual(res.content_type, "text/event-stream")

                async def receive():
                    packet = await asyncio.wait_for(res.content.readline(), 2)
                    self.assertTrue(packet.startswith(b"data: "))
                    self.assertEqual(await asyncio.wait_for(res.content.readline(), 2), b"\n")
                    return json.loads(packet[6:])

                self.assertEqual((await receive())["status"], "online")
                self.feed.publish(types.UserStatusOffline(instant(time.time())))
                self.profile.check()
                self.assertEqual((await receive())["status"], "recent")
                self.assertEqual(await receive(), await self.snapshot())
                with patch.object(server, "MAX_STREAMS", 1):
                    self.assertEqual((await self.client.get("/api/profile/events")).status, 503)
                self.assertEqual((await self.client.post("/api/profile")).status, 405)
        for _ in range(25):
            if not self.profile.listeners:
                break
            await asyncio.sleep(0.02)
        self.assertFalse(self.profile.listeners)
