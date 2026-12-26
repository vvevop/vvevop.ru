"""Собирает автономные страницы сайта из обычных HTML, CSS и JS."""

import argparse
import html
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote


PAGES = {
    "/": "index.html", "/en/": "en/index.html",
    "/projects": "projects.html", "/en/projects": "en/projects.html",
    "/links": "links.html", "/en/links": "en/links.html",
}
SCRIPTS = ("language.js", "profile.js", "links.js")


def read(path):
    if path.stat().st_size > 256 * 1024:
        raise ValueError(f"Too large to inline: {path.name}")
    return path.read_text(encoding="utf-8").strip()


def svg_url(path):
    # Оставляем SVG текстом, чтобы повторяющиеся фрагменты сжимались вместе с HTML.
    svg = re.sub(r">\s+<", "><", read(path))
    return "data:image/svg+xml," + quote(svg, safe=" /:;=(),.-")


class Page(HTMLParser):
    """Разбираем атрибуты независимо от форматирования. Сам HTML сохраняем как есть."""

    def __init__(self, path, source, css, icons):
        super().__init__()
        self.path, self.source = path, source
        self.lines = [0] + [m.end() for m in re.finditer("\n", source)]
        self.css, self.icons = css, icons
        self.edits = []
        self.start, self.end = {}, {}
        self.lang = self.title = self.description = self.active = ""
        self.script = None
        self.budget = 96 * 1024
        self.feed(source)
        self.close()
        if not (self.lang and self.title and self.description and self.active == path
                and "header" in self.start and "main" in self.start and "footer" in self.end
                and "body" in self.end and self.css is None):
            raise ValueError(f"Check metadata, menu, styles and page structure in {PAGES[path]}")

    def position(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        raw = self.get_starttag_text()
        pos = self.position()
        self.start.setdefault(tag, pos)
        if tag == "html":
            self.lang = attrs.get("lang")
        elif tag == "meta" and attrs.get("name") == "description":
            self.description = attrs.get("content")
        elif tag == "a" and attrs.get("aria-current") == "page":
            self.active = attrs.get("href")
        elif tag == "script" and attrs.get("src") in {"/" + name for name in SCRIPTS}:
            self.script = pos
        elif tag == "link" and attrs.get("rel") == "stylesheet":
            if attrs.get("href") == "/theme.css":
                self.edits.append((pos, pos + len(raw), ""))
            elif attrs.get("href") == "/index.css":
                self.edits.append((pos, pos + len(raw), f"<style>\n{self.css}\n</style>"))
                self.css = None
        elif tag == "img" and attrs.get("src") in self.icons:
            url = self.icons[attrs["src"]]
            if len(url) <= self.budget:
                self.budget -= len(url)
                self.edits.append((pos, pos + len(raw), raw.replace(attrs["src"], url, 1)))

    def handle_data(self, data):
        if "title" in self.start and "title" not in self.end:
            self.title += data.strip()

    def handle_endtag(self, tag):
        pos = self.position()
        end = self.source.index(">", pos) + 1
        self.end[tag] = end
        if tag == "script" and self.script is not None:
            self.edits.append((self.script, end, ""))
            self.script = None
        elif tag == "body":
            self.body_end = pos

    def render(self, start, end):
        parts = []
        for left, right, replacement in self.edits:
            if start <= left < end:
                parts.extend((self.source[start:left], replacement))
                start = right
        return "".join(parts) + self.source[start:end]

    def template(self):
        body = self.render(self.start["header"], self.end["footer"])
        return (f'<template data-path="{self.path}" data-lang="{html.escape(self.lang)}" '
                f'data-title="{html.escape(self.title)}" data-description="{html.escape(self.description)}">'
                f'{body}</template>')


def build(root, theme=None):
    sources = {path: read(root / name) for path, name in PAGES.items()}
    icons = {"/panda.svg": svg_url(root / "panda.svg")}
    css = (theme or read(root / "theme.css")) + "\n" + read(root / "index.css")
    # Читаем только небольшие иконки из каталога сайта. Большие файлы остаются по ссылке.
    used = set(re.findall(r"/svg/[\w.-]+\.svg", "\n".join(sources.values()) + css))
    for icon in (root / "svg").glob("*.svg"):
        url = f"/svg/{icon.name}"
        if url in used and icon.stat().st_size <= 8192 and len(icons) < 64:
            icons[url] = svg_url(icon)
    if "/svg/external.svg" in icons:
        css = css.replace("/svg/external.svg", icons["/svg/external.svg"])
    scripts = "\n".join(f"<script>\n{read(root / name)}\n</script>" for name in SCRIPTS)
    pages = {path: Page(path, source, css, icons) for path, source in sources.items()}

    fragments = {path: page.template() for path, page in pages.items()}
    for path, page in pages.items():
        # Ставим переводы одного раздела рядом для лучшего сжатия общей графики.
        pair = path[3:] if path.startswith("/en/") else "/en" + path
        others = "\n".join([fragments[pair]] +
                           [fragment for url, fragment in fragments.items() if url not in (path, pair)])
        yield PAGES[path], (page.render(0, page.body_end) + others + "\n" + scripts + "\n"
                            + page.source[page.body_end:] + "\n")


def write(root, output, theme=None):
    for name, page in build(root, theme):
        destination = output / name
        destination.parent.mkdir(exist_ok=True, parents=True)
        destination.write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--in-place", action="store_true", help="только в каталоге публикации")
    mode.add_argument("--output", type=Path, help="каталог для собранных HTML")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    write(root, root if args.in_place else args.output)
