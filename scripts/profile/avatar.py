"""Источник картинки — только публичная страница, без авторизации в Telegram."""

import hashlib
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlsplit

from PIL import Image

from ..theme import palette

PROFILE_URL = "https://t.me/vvevop"


class ProfilePage(HTMLParser):
    photo = None
    has_user = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "a" and attrs.get("href") == "tg://resolve?domain=vvevop":
            self.has_user = True
        if tag == "img" and "tgme_page_photo_image" in classes:
            self.photo = attrs.get("src")


def public_photo_url(html):
    page = ProfilePage()
    page.feed(html)
    page.close()
    if not page.has_user or not re.search(r">\s*@vvevop\s*<", html, re.I):
        raise ValueError("Unexpected Telegram profile page")
    if not page.photo:
        return None
    url = urlsplit(page.photo)
    if (url.scheme != "https" or not re.fullmatch(r"cdn\d+\.(telesco\.pe|cdn-telegram\.org)", url.netloc)
            or not url.path.startswith("/file/")):
        raise ValueError("Unexpected Telegram image address")
    return page.photo


async def download(session, url, mime, limit):
    async with session.get(url, allow_redirects=False) as response:
        if response.status != 200 or response.content_type != mime:
            raise ValueError("Unexpected response from Telegram")
        data = bytearray()
        async for part in response.content.iter_chunked(65536):
            data.extend(part)
            if len(data) > limit:
                raise ValueError("Response too large")
        return bytes(data)


def normalize(raw):
    with Image.open(BytesIO(raw), formats=["JPEG"]) as image:
        if not (32 <= image.width <= 2048 and 32 <= image.height <= 2048):
            raise ValueError("Unexpected profile photo size")
        stream = BytesIO()
        rgb = image.convert("RGB")
        rgb.info.clear()
        rgb.save(stream, "JPEG", quality=88, optimize=True)
        return stream.getvalue()


@dataclass(frozen=True)
class Avatar:
    url: str
    jpg: bytes
    digest: str
    theme: dict


async def fetch_avatar(session, current, force=False):
    html = await download(session, PROFILE_URL, "text/html", 256 * 1024)
    url = public_photo_url(html.decode("utf-8"))
    if url is None:
        return None
    if current and url == current.url and not force:
        return current
    jpg = normalize(await download(session, url, "image/jpeg", 2 * 1024 * 1024))
    with Image.open(BytesIO(jpg), formats=["JPEG"]) as image:
        theme = palette(image)
    return Avatar(url, jpg, hashlib.sha256(jpg).hexdigest(), theme)
