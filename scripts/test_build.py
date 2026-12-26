"""Проверки публикации. Не требуют доступа в сеть или сторонних пакетов."""

import gzip
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from .build import PAGES, SCRIPTS, build, read, write


ROOT = Path(__file__).resolve().parents[1]


class BuildTests(unittest.TestCase):
    def test_direct_and_embedded_pages(self):
        pages = dict(build(ROOT))
        for path, name in PAGES.items():
            page = pages[name]
            main, templates = page.split("<template ", 1)
            self.assertRegex(main, r"""aria-current\s*=\s*['"]page['"]""")
            self.assertEqual(len(re.findall(r"<h1\b", main)), 1)
            self.assertEqual(templates.count("data-path="), len(PAGES) - 1)
            self.assertNotIn(f'data-path="{path}"', templates)
            self.assertEqual(page.count("<script>"), len(SCRIPTS))
            self.assertNotIn('rel="stylesheet"', page)
            self.assertNotIn("<script defer", page)
            self.assertIn("data:image/svg+xml,", page)
            for other in PAGES.keys() - {path}:
                self.assertIn(f'data-path="{other}"', templates)
            print(f"{path}  {len(gzip.compress(page.encode())):,} bytes (gzip)")

    def test_edit_once(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for name in (*PAGES.values(), *SCRIPTS, "index.css", "theme.css", "panda.svg"):
                (root / name).parent.mkdir(exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)
            shutil.copytree(ROOT / "svg", root / "svg")
            page = root / "links.html"
            original = read(page)
            updated = re.sub(r"(<h1\b[^>]*>)", r"\1Новая подпись &amp; ", original)
            updated = re.sub(r"<title\b[^>]*>.*?</title>", '<title>Тест "кавычек" &amp; идей</title>',
                             updated, flags=re.S)
            # Обычный редактор может изменить кавычки, отступы и порядок атрибутов.
            updated = re.sub(r'<meta\b[^>]*\bname=["\']description["\'][^>]*>',
                             """<meta content='Описание "страницы" &amp; ссылки'\n name='description'>""",
                             updated)
            updated = updated.replace('href="/links" aria-current="page"', "aria-current='page' href='/links'")
            updated = updated.replace('rel="stylesheet" href="/index.css"', "href='/index.css'\n rel='stylesheet'")
            updated = updated.replace('defer src="/links.js"', "src='/links.js' defer")
            page.write_text(updated, encoding="utf-8")
            with (root / "index.css").open("a", encoding="utf-8") as css:
                css.write("\nh1 { font-weight: 500; }")
            before = page.read_bytes()
            write(root, root / "out")
            self.assertEqual(page.read_bytes(), before)
            for name in PAGES.values():
                result = read(root / "out" / name)
                self.assertEqual(result.count("Новая подпись &amp; "), 1)
                self.assertIn("h1 { font-weight: 500; }", result)
                self.assertNotIn("src='/links.js'", result)
                if name != "links.html":
                    self.assertIn('data-title="Тест &quot;кавычек&quot; &amp; идей"', result)
                    self.assertIn('data-description="Описание &quot;страницы&quot; &amp; ссылки"', result)
            # FTPS собирает страницы на месте в одноразовой рабочей копии.
            write(root, root)
            for name in PAGES.values():
                self.assertEqual(read(root / name), read(root / "out" / name))

    def test_live_theme(self):
        css = ":root { --lamp: #543210; }"
        for _, page in build(ROOT, css):
            self.assertEqual(page.count(css), 1)
            self.assertNotIn('href="/theme.css"', page)
