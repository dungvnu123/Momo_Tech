import tempfile
import unittest
from pathlib import Path

from app.backend.web.assets import asset_url, version_assets


class WebAssetTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "styles").mkdir()
        (self.root / "index.html").write_text(
            '<link href="style.css"><script src="app.js"></script>', encoding="utf8"
        )
        (self.root / "style.css").write_text('@import url("styles/layout.css");', encoding="utf8")
        (self.root / "styles/layout.css").write_text(".icon { width: 20px; }", encoding="utf8")
        (self.root / "app.js").write_text(
            'const icon = `<use href="icons.svg#${name}"></use>`;', encoding="utf8"
        )

    def test_html_imports_and_dynamic_svg_use_the_same_version(self):
        version = version_assets(self.root)
        self.assertIn('href="style.css?v=' + version + '"', (self.root / "index.html").read_text())
        self.assertIn("styles/layout.css?v=" + version, (self.root / "style.css").read_text())
        self.assertIn("icons.svg?v=" + version + "#${name}", (self.root / "app.js").read_text())

    def test_repeated_build_is_idempotent(self):
        first = version_assets(self.root)
        source = (self.root / "index.html").read_bytes()
        self.assertEqual(version_assets(self.root), first)
        self.assertEqual((self.root / "index.html").read_bytes(), source)

    def test_nested_stylesheet_change_refreshes_entrypoint_urls(self):
        first = version_assets(self.root)
        (self.root / "styles/layout.css").write_text(".icon { width: 24px; }", encoding="utf8")
        second = version_assets(self.root)
        self.assertNotEqual(first, second)
        self.assertNotIn(first, (self.root / "index.html").read_text())
        self.assertIn(second, (self.root / "style.css").read_text())

    def test_external_urls_navigation_and_data_are_preserved(self):
        for url in (
            "https://example.com/icon.svg?v=old",
            "//example.com/a.js",
            "data:image/svg+xml,hello",
            "/api/me",
            "/vi/",
            "#source",
        ):
            with self.subTest(url=url):
                self.assertEqual(asset_url(url, "new"), url)

    def test_existing_parameters_and_fragment_survive_version_replacement(self):
        self.assertEqual(
            asset_url("icons.svg?theme=dark&v=old#lock", "new"), "icons.svg?theme=dark&v=new#lock"
        )
