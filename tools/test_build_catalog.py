#!/usr/bin/env python3
"""Tests of tools/build-catalog.py with a small made-up repository and Arch data.

    python3 -I tools/test_build_catalog.py
"""
import gzip
import importlib.util
import io
import json
import os
import tarfile
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("build_catalog", os.path.join(HERE, "build-catalog.py"))
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)

EXTRA_XML = """<?xml version="1.0" encoding="utf-8"?>
<components version="1.0" origin="archlinux-arch-extra" time="2026-10-17T10:07:46Z">
<component type="desktop-application">
  <id>org.example.Paint</id>
  <name>Paint</name>
  <name xml:lang="id">Lukis</name>
  <summary>Paint pictures</summary>
  <description><p>Paint with <em>brushes</em>.</p><ul><li>Layers</li><li>Filters</li></ul></description>
  <description xml:lang="id"><p>Melukis dengan kuas.</p></description>
  <description xml:lang="de"><p>Malen.</p></description>
  <developer id="org.example"><name xml:lang="de">Das Team</name><name>The team</name></developer>
  <project_license>GPL-3.0-or-later</project_license>
  <pkgname>paint</pkgname>
  <launchable type="desktop-id">paint.desktop</launchable>
  <icon type="cached" width="64" height="64">paint_paint.jxl</icon>
  <icon type="cached" width="128" height="128">paint_paint.jxl</icon>
  <url type="homepage">https://paint.example.org/</url>
  <screenshots>
    <screenshot><image type="source" width="800" height="600">https://paint.example.org/2.png</image></screenshot>
    <screenshot type="default"><image type="source">https://paint.example.org/1.png</image><caption>Main window</caption></screenshot>
  </screenshots>
</component>
<component type="desktop-application">
  <id>org.example.Office.Writer</id><name>Writer</name><summary>Write</summary><pkgname>office</pkgname>
</component>
<component type="desktop-application">
  <id>org.example.Office.Calc</id><name>Calc</name><summary>Count</summary><pkgname>office</pkgname>
</component>
<component type="desktop-application">
  <id>org.example.Chat</id><name>Chat</name><summary>Talk</summary>
  <project_license>LicenseRef-custom</project_license><pkgname>chat</pkgname>
</component>
</components>
"""

MULTILIB_XML = """<?xml version="1.0" encoding="utf-8"?>
<components version="1.0" origin="archlinux-arch-multilib" time="2026-10-17T10:08:00Z">
<component type="desktop-application">
  <id>com.example.Games</id><name>Games</name><summary>A game store</summary>
  <project_license>LicenseRef-proprietary</project_license><pkgname>games</pkgname>
</component>
</components>
"""

DOT_APPS_XML = """<?xml version="1.0" encoding="utf-8"?>
<components version="1.0" origin="dot-apps">
<component type="desktop-application">
  <id>ai.example.sheet</id><pkgname>ai.example.sheet</pkgname><name>Sheet</name><summary>Count things</summary>
  <project_license>MIT OR Apache-2.0</project_license>
  <icon type="stock">ai.example.sheet</icon><icon type="cached" width="128" height="128">ai.example.sheet.png</icon>
  <screenshots><screenshot type="default"><image>https://sheet.example.org/shot.png</image></screenshot></screenshots>
</component>
</components>
"""

CORE_XML = """<?xml version="1.0" encoding="utf-8"?><components version="1.0" origin="archlinux-arch-core"></components>"""

PACKAGES = {
    "core": [("tool", "1.0-1", "MIT", "https://tool.example.org", "A tool")],
    "extra": [("paint", "3.2-1", "GPL-3.0-or-later", "https://paint.example.org", "Paint program"),
              ("office", "26.8-1", "MPL-2.0", "https://office.example.org", "Office suite"),
              ("chat", "1.0-1", "LicenseRef-custom", "https://chat.example.org", "Chat")],
    "multilib": [("games", "1.0-1", "LicenseRef-games", "https://games.example.org", "Game store")],
    "dot-apps": [("ai.example.sheet", "0.20.0-1", "MIT OR Apache-2.0", "https://sheet.example.org", "Sheets")],
}


def write(path, text, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        f.write(text)


def make_db(path, packages):
    with tarfile.open(path, "w:gz") as db:
        for name, version, licence, url, desc in packages:
            data = f"%NAME%\n{name}\n\n%VERSION%\n{version}\n\n%DESC%\n{desc}\n\n%URL%\n{url}\n\n%LICENSE%\n{licence}\n\n".encode()
            info = tarfile.TarInfo(f"{name}-{version}/desc")
            info.size = len(data)
            db.addfile(info, io.BytesIO(data))


class Catalog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.root, self.appstream, self.sync, self.out = (os.path.join(t, d) for d in ("repo", "appstream", "sync", "out"))
        for repo, xml in (("core", CORE_XML), ("extra", EXTRA_XML), ("multilib", MULTILIB_XML), ("dot-apps", DOT_APPS_XML)):
            write(os.path.join(self.appstream, "xml", f"{repo}.xml.gz"), gzip.compress(xml.encode()), "wb")
        write(os.path.join(self.appstream, "icons", "archlinux-arch-extra", "128x128", "paint_paint.jxl"), b"jxl128", "wb")
        write(os.path.join(self.appstream, "icons", "archlinux-arch-extra", "64x64", "paint_paint.jxl"), b"jxl64", "wb")
        write(os.path.join(self.appstream, "icons", "dot-apps", "128x128", "ai.example.sheet.png"), b"png128", "wb")
        os.makedirs(self.sync)
        for repo, packages in PACKAGES.items():
            make_db(os.path.join(self.sync, f"{repo}.db"), packages)
        write(os.path.join(self.root, "categories.toml"), textwrap.dedent("""\
            [[category]]
            id = "create"
            name = { en = "Create", id = "Kreasi" }
            [[category]]
            id = "play"
            name = { en = "Play" }
            """))
        self.app("paint", 'package = "paint"\ncategory = "create"\nnote = { en = "Good.", id = "Bagus." }\n')
        self.app("games", 'package = "games"\ncategory = "play"\n')
        self.home('[[featured]]\napp = "paint"\ntitle = { en = "Paint" }\ntext = { en = "Try it" }\n'
                  '[[row]]\ntitle = { en = "Picks" }\napps = ["paint", "games"]\n')

    def tearDown(self):
        self.tmp.cleanup()

    def app(self, name, text):
        write(os.path.join(self.root, "apps", name, "app.toml"), text)

    def home(self, text):
        write(os.path.join(self.root, "home.toml"), text)

    def build(self):
        return bc.build(self.root, self.appstream, self.sync, self.out, convert=False)

    def catalog(self):
        problems = self.build()
        self.assertEqual(list(problems), [])
        with open(os.path.join(self.out, "catalog.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_builds_the_catalogue(self):
        c = self.catalog()
        self.assertEqual(c["format"], 1)
        self.assertEqual(c["appstream"], "2026-10-17T10:07:46Z")
        self.assertEqual([x["id"] for x in c["categories"]], ["create", "play"])
        self.assertEqual(c["categories"][1]["name"], {"en": "Play"})
        self.assertEqual(c["home"]["rows"][0]["apps"], ["paint", "games"])
        paint = {a["id"]: a for a in c["apps"]}["paint"]
        self.assertEqual(paint["repo"], "extra")
        self.assertEqual(paint["component"], "org.example.Paint")
        self.assertEqual(paint["name"], {"en": "Paint", "id": "Lukis"})
        self.assertEqual(paint["description"]["en"], [{"p": "Paint with brushes."}, {"list": ["Layers", "Filters"]}])
        self.assertEqual(paint["description"]["id"], [{"p": "Melukis dengan kuas."}])
        self.assertEqual(paint["developer"], "The team")
        self.assertEqual(paint["note"], {"en": "Good.", "id": "Bagus."})
        self.assertEqual(paint["licence"], "GPL-3.0-or-later")
        self.assertFalse(paint["proprietary"])
        self.assertEqual(paint["homepage"], "https://paint.example.org/")
        self.assertEqual(paint["desktop_id"], "paint.desktop")

    def test_default_screenshot_comes_first(self):
        paint = {a["id"]: a for a in self.catalog()["apps"]}["paint"]
        self.assertEqual([s["url"] for s in paint["screenshots"]],
                         ["https://paint.example.org/1.png", "https://paint.example.org/2.png"])
        self.assertEqual(paint["screenshots"][0]["caption"], {"en": "Main window"})
        self.assertEqual((paint["screenshots"][1]["width"], paint["screenshots"][1]["height"]), (800, 600))

    def test_the_128_pixel_icon_is_copied(self):
        paint = {a["id"]: a for a in self.catalog()["apps"]}["paint"]
        self.assertEqual(paint["icon"], "icon-paint.jxl")
        with open(os.path.join(self.out, "icon-paint.jxl"), "rb") as f:
            self.assertEqual(f.read(), b"jxl128")

    def test_licence_ref_proprietary_is_labelled(self):
        games = {a["id"]: a for a in self.catalog()["apps"]}["games"]
        self.assertTrue(games["proprietary"])
        self.assertEqual(games["repo"], "multilib")

    def test_an_unknown_licence_must_be_reviewed(self):
        self.app("chat", 'package = "chat"\ncategory = "play"\n')
        problems = self.build()
        self.assertEqual(len(problems), 1)
        self.assertIn("set `proprietary`", problems[0])
        self.app("chat", 'package = "chat"\ncategory = "play"\nproprietary = true\n')
        chat = {a["id"]: a for a in self.catalog()["apps"]}["chat"]
        self.assertTrue(chat["proprietary"])

    def test_several_applications_need_a_component(self):
        self.app("office", 'package = "office"\ncategory = "create"\n')
        problems = self.build()
        self.assertEqual(len(problems), 1)
        self.assertIn("org.example.Office.Writer, org.example.Office.Calc", problems[0])
        self.app("office", 'package = "office"\ncategory = "create"\ncomponent = "org.example.Office.Calc"\nname = { en = "Office" }\n')
        office = {a["id"]: a for a in self.catalog()["apps"]}["office"]
        self.assertEqual(office["component"], "org.example.Office.Calc")
        self.assertEqual(office["name"], {"en": "Office"})
        self.assertEqual(office["summary"], {"en": "Count"})

    def test_a_package_without_appstream_needs_texts(self):
        self.app("tool", 'package = "tool"\ncategory = "create"\n')
        problems = self.build()
        self.assertEqual(len(problems), 1)
        self.assertIn("no AppStream data", problems[0])
        self.app("tool", 'package = "tool"\ncategory = "create"\nname = { en = "Tool" }\nsummary = { en = "Does things", id = "Melakukan sesuatu" }\n')
        tool = {a["id"]: a for a in self.catalog()["apps"]}["tool"]
        self.assertEqual(tool["summary"], {"en": "Does things", "id": "Melakukan sesuatu"})
        self.assertEqual(tool["licence"], "MIT")
        self.assertEqual(tool["repo"], "core")
        self.assertNotIn("icon", tool)

    def test_every_problem_is_reported_and_nothing_is_written(self):
        self.app("ghost", 'package = "ghost"\ncategory = "create"\n')
        self.app("odd", 'package = "paint"\ncategory = "nowhere"\ncolour = "red"\n')
        self.home('[[row]]\ntitle = { en = "Picks" }\napps = ["paint", "missing"]\n')
        problems = self.build()
        text = "\n".join(problems)
        for expected in ("`ghost` is not in core, extra, multilib, dot-apps", "already in apps/", "unknown category `nowhere`",
                         "unknown keys: colour", "unknown apps: missing"):
            self.assertIn(expected, text)
        self.assertFalse(os.path.exists(os.path.join(self.out, "catalog.json")))

    def test_a_bad_folder_name_is_refused(self):
        self.app("Paint_2", 'package = "games"\ncategory = "play"\n')
        self.assertIn("folder name", "\n".join(self.build()))

    def test_missing_repository_is_reported(self):
        for repo in ("multilib", "dot-apps"):
            os.remove(os.path.join(self.sync, f"{repo}.db"))
        text = "\n".join(self.build())
        self.assertIn("multilib.db: missing (enable the repository", text)
        self.assertIn("dot-apps.db: missing (enable the repository", text)

    def test_a_dot_apps_application_keeps_its_png_icon(self):
        self.app("sheet", 'package = "ai.example.sheet"\ncategory = "create"\nsummary = { id = "Menghitung" }\n')
        sheet = {a["id"]: a for a in self.catalog()["apps"]}["sheet"]
        self.assertEqual((sheet["repo"], sheet["icon"]), ("dot-apps", "icon-sheet.png"))
        self.assertEqual(sheet["summary"], {"en": "Count things", "id": "Menghitung"})
        self.assertFalse(sheet["proprietary"])
        self.assertEqual([s["url"] for s in sheet["screenshots"]], ["https://sheet.example.org/shot.png"])
        with open(os.path.join(self.out, "icon-sheet.png"), "rb") as f:
            self.assertEqual(f.read(), b"png128")


if __name__ == "__main__":
    unittest.main()
