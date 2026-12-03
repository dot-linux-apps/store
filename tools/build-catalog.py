#!/usr/bin/env python3
"""Builds the Dot Store catalogue from this repository and Arch's own data.

    tools/build-catalog.py --appstream DIR --sync DIR --out DIR [--no-convert]

--appstream  the AppStream data of Arch (`archlinux-appstream-data`: /usr/share/swcatalog),
             with xml/<repo>.xml.gz and icons/<origin>/<size>/<file>.jxl, plus the
             collection of dot-apps (dot-apps-appstream.tar.gz, PNG icons) unpacked into it
--sync       pacman's sync databases (/var/lib/pacman/sync: core.db, extra.db, multilib.db,
             dot-apps.db)
--out        where catalog.json and the icons (icon-<app>.png) are written
--no-convert keep the icons as JPEG XL (icon-<app>.jxl) instead of running `djxl` (tests)

Reads apps/<id>/app.toml, categories.toml and home.toml, checks every entry against the
databases (the package exists, its AppStream component is found and unambiguous, the
category and the home page refer to known entries) and writes one catalog.json for the
store. Every problem is reported; the exit status is 1 when there is any.

The catalogue carries what the store shows and cannot read from pacman (names and texts in
English and Indonesian, screenshots, icon, licence, homepage); the version and the sizes are
read by the store from the local pacman database, so they are never stale.
"""
import argparse
import datetime
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
import xml.etree.ElementTree as ET

# Arch's repositories, then Dot's own repository of developers' packages (dot-linux-apps/packages),
# whose AppStream collection has the same layout (xml/dot-apps.xml.gz, icons/dot-apps/...).
REPOS = ("core", "extra", "multilib", "dot-apps")
LANGS = ("en", "id")
APP_KEYS = {"package", "category", "component", "proprietary", "name", "summary", "note"}
TEXT_KEYS = {"name", "summary", "note"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
MAX_SCREENSHOTS = 6
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


class Problems(list):
    def add(self, where, text):
        self.append(f"{where}: {text}")


def read_toml(path, problems):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        problems.add(path, f"cannot read: {e}")
        return None


def text_table(value, where, key, problems, required_en=True):
    """A {en, id} table from a TOML value; only known languages, strings only."""
    if not isinstance(value, dict):
        problems.add(where, f"`{key}` must be a table with `en` (and `id`)")
        return None
    unknown = set(value) - set(LANGS)
    if unknown:
        problems.add(where, f"`{key}` has unknown languages: {', '.join(sorted(unknown))}")
    if required_en and not isinstance(value.get("en"), str):
        problems.add(where, f"`{key}.en` is required")
    return {lang: value[lang].strip() for lang in LANGS if isinstance(value.get(lang), str)}


# ---------------------------------------------------------------- pacman databases

def read_sync(sync_dir, problems):
    """Package name -> {repo, version, licence, url, desc} from the sync databases."""
    packages = {}
    for repo in REPOS:
        path = os.path.join(sync_dir, f"{repo}.db")
        if not os.path.exists(path):
            problems.add(path, "missing (enable the repository in pacman.conf and sync)")
            continue
        with tarfile.open(path, "r:*") as db:
            for member in db.getmembers():
                if not member.name.endswith("/desc"):
                    continue
                fields = parse_desc(db.extractfile(member).read().decode("utf-8", "replace"))
                name = fields.get("NAME", [None])[0]
                if name:
                    packages[name] = {
                        "repo": repo,
                        "version": fields.get("VERSION", [""])[0],
                        "licence": " AND ".join(fields.get("LICENSE", [])),
                        "url": fields.get("URL", [""])[0],
                        "desc": fields.get("DESC", [""])[0],
                    }
    return packages


def parse_desc(text):
    fields, key = {}, None
    for line in text.splitlines():
        if line.startswith("%") and line.endswith("%"):
            key = line.strip("%")
            fields[key] = []
        elif line and key:
            fields[key].append(line)
    return fields


# ---------------------------------------------------------------- AppStream

def read_appstream(appstream_dir, problems):
    """Package name -> [(origin, component element)], and the time of the extra data."""
    components, stamp = {}, None
    for repo in REPOS:
        path = os.path.join(appstream_dir, "xml", f"{repo}.xml.gz")
        if not os.path.exists(path):
            problems.add(path, "missing")
            continue
        with gzip.open(path) as f:
            root = ET.parse(f).getroot()
        origin = root.get("origin", f"archlinux-arch-{repo}")
        if repo == "extra":
            stamp = root.get("time")
        for component in root.findall("component"):
            package = component.findtext("pkgname")
            if package:
                components.setdefault(package, []).append((origin, component))
    return components, stamp


def squash(text):
    return re.sub(r"\s+", " ", text or "").strip()


def localized(component, tag):
    """{en, id} of a translated element such as <name> or <summary>."""
    out = {}
    for element in component.findall(tag):
        lang = element.get(XML_LANG)
        if lang is None:
            out.setdefault("en", squash(element.text))
        elif lang == "id":
            out.setdefault("id", squash(element.text))
    return {k: v for k, v in out.items() if v}


def blocks_of(element, lang=None):
    """The paragraphs and lists of one <description>; with `lang`, only the children
    marked with that language (the metainfo style, xml:lang on each <p> and <li>)."""
    out = []
    for child in element:
        if child.tag == "p":
            if (child.get(XML_LANG) or None) != lang:
                continue
            text = squash("".join(child.itertext()))
            if text:
                out.append({"p": text})
        elif child.tag in ("ul", "ol"):
            items = [squash("".join(li.itertext())) for li in child if (li.get(XML_LANG) or None) == lang]
            items = [i for i in items if i]
            if items:
                out.append({"list": items})
    return out


def description(component):
    """{en: blocks, id: blocks}; a block is {"p": text} or {"list": [items]}.

    The collection data of Arch has one <description> per language (xml:lang on the
    element); a metainfo file may instead mark each paragraph. Both are read; a language
    without its own text is left out and the store falls back to English."""
    out = {}
    for element in component.findall("description"):
        lang = element.get(XML_LANG)
        if lang is None:
            blocks = blocks_of(element)
            if blocks:
                out["en"] = blocks
            if "id" not in out:
                marked = blocks_of(element, "id")
                if marked:
                    out["id"] = marked
        elif lang == "id":
            blocks = blocks_of(element)
            if blocks:
                out["id"] = blocks
    if "en" not in out:
        return {}
    return out


def screenshots(component):
    shots = []
    for shot in component.findall("screenshots/screenshot"):
        # An <image> without a type is a source image too (the metainfo style).
        image = shot.find("image[@type='source']")
        if image is None:
            image = next((i for i in shot.findall("image") if i.get("type") is None), None)
        if image is None or not (image.text or "").strip():
            continue
        entry = {"url": image.text.strip()}
        if image.get("width") and image.get("height"):
            entry["width"], entry["height"] = int(image.get("width")), int(image.get("height"))
        caption = localized(shot, "caption")
        if caption:
            entry["caption"] = caption
        if shot.get("type") == "default":
            shots.insert(0, entry)
        else:
            shots.append(entry)
    return shots[:MAX_SCREENSHOTS]


def cached_icon(origin, component):
    """(origin, size, file) of the largest cached icon, preferring 128 pixels."""
    best = None
    for icon in component.findall("icon[@type='cached']"):
        size = int(icon.get("width") or 0)
        if not icon.text:
            continue
        rank = (size == 128, size)
        if best is None or rank > best[0]:
            best = (rank, f"{size}x{icon.get('height') or size}", icon.text.strip())
    return None if best is None else (origin, best[1], best[2])


def choose_component(app_id, entry, candidates, problems):
    wanted = entry.get("component")
    if wanted:
        for origin, component in candidates:
            if component.findtext("id") == wanted:
                return origin, component
        ids = ", ".join(c.findtext("id") for _, c in candidates) or "none"
        problems.add(app_id, f"component `{wanted}` not found for `{entry['package']}` (has: {ids})")
        return None
    apps = [(o, c) for o, c in candidates if c.get("type") == "desktop-application"]
    if len(apps) == 1:
        return apps[0]
    if len(apps) > 1:
        ids = ", ".join(c.findtext("id") for _, c in apps)
        problems.add(app_id, f"`{entry['package']}` has several applications, set `component` to one of: {ids}")
    return None


# ---------------------------------------------------------------- the catalogue

def build(root, appstream_dir, sync_dir, out_dir, convert=True, djxl="djxl"):
    problems = Problems()
    packages = read_sync(sync_dir, problems)
    components, stamp = read_appstream(appstream_dir, problems)

    categories_file = read_toml(os.path.join(root, "categories.toml"), problems) or {}
    categories, category_ids = [], set()
    for i, cat in enumerate(categories_file.get("category", [])):
        where = f"categories.toml category {i + 1}"
        cid = cat.get("id")
        if not isinstance(cid, str) or not ID_RE.match(cid):
            problems.add(where, "`id` must be lower case letters, digits and -")
            continue
        if cid in category_ids:
            problems.add(where, f"duplicate id `{cid}`")
        category_ids.add(cid)
        name = text_table(cat.get("name"), where, "name", problems)
        categories.append({"id": cid, "name": name})

    apps, packages_seen, icons = [], {}, []
    apps_dir = os.path.join(root, "apps")
    for app_id in sorted(os.listdir(apps_dir)):
        path = os.path.join(apps_dir, app_id, "app.toml")
        where = f"apps/{app_id}/app.toml"
        if not os.path.isfile(path):
            problems.add(f"apps/{app_id}", "no app.toml")
            continue
        if not ID_RE.match(app_id):
            problems.add(where, "the folder name must be lower case letters, digits and -")
            continue
        entry = read_toml(path, problems)
        if entry is None:
            continue
        unknown = set(entry) - APP_KEYS
        if unknown:
            problems.add(where, f"unknown keys: {', '.join(sorted(unknown))}")
        package = entry.get("package")
        if not isinstance(package, str):
            problems.add(where, "`package` is required")
            continue
        if package in packages_seen:
            problems.add(where, f"package `{package}` is already in apps/{packages_seen[package]}")
        packages_seen[package] = app_id
        if entry.get("category") not in category_ids:
            problems.add(where, f"unknown category `{entry.get('category')}`")
        info = packages.get(package)
        if info is None:
            problems.add(where, f"package `{package}` is not in {', '.join(REPOS)}")
            continue
        # English may be left out when AppStream has it (an entry that only adds Indonesian).
        texts = {k: text_table(entry[k], where, k, problems, required_en=False) for k in TEXT_KEYS if k in entry}

        app = {"id": app_id, "package": package, "repo": info["repo"], "category": entry.get("category")}
        chosen = choose_component(where, entry, components.get(package, []), problems)
        if chosen:
            origin, component = chosen
            app["component"] = component.findtext("id")
            app["name"] = localized(component, "name")
            app["summary"] = localized(component, "summary")
            desc = description(component)
            if desc:
                app["description"] = desc
            shots = screenshots(component)
            if shots:
                app["screenshots"] = shots
            developer = component.find("developer")
            developer = localized(developer, "name") if developer is not None else localized(component, "developer_name")
            if developer.get("en"):
                app["developer"] = developer["en"]
            licence = squash(component.findtext("project_license")) or info["licence"]
            homepage = component.findtext("url[@type='homepage']") or info["url"]
            desktop = component.findtext("launchable[@type='desktop-id']")
            if desktop:
                app["desktop_id"] = desktop.strip()
            icon = cached_icon(origin, component)
        else:
            if not (texts.get("name", {}).get("en") and texts.get("summary", {}).get("en")):
                if not any(p.startswith(where) for p in problems):
                    problems.add(where, f"`{package}` has no AppStream data: give `name` and `summary`")
                continue
            licence, homepage, icon = info["licence"], info["url"], None
        # The entry's own texts win over AppStream (for a clearer name or an Indonesian text).
        for key in ("name", "summary"):
            if key in texts:
                app[key] = {**app.get(key, {}), **texts[key]}
        if "note" in texts:
            app["note"] = texts["note"]
        app["licence"] = licence
        # Only LicenseRef-* in the licence means no known free licence: someone must look
        # and say. LicenseRef-proprietary (AppStream's own word) needs no review.
        tokens = [t for t in re.split(r"[\s()]+", licence) if t and t.lower() not in ("and", "or", "with")]
        if "proprietary" in entry:
            if not isinstance(entry["proprietary"], bool):
                problems.add(where, "`proprietary` must be true or false")
            app["proprietary"] = entry["proprietary"] is True
        elif "LicenseRef-proprietary" in tokens:
            app["proprietary"] = True
        elif not tokens or all(t.startswith("LicenseRef-") for t in tokens):
            problems.add(where, f"licence `{licence or 'none'}` is not a known free licence: set `proprietary`")
        else:
            app["proprietary"] = False
        if homepage:
            app["homepage"] = homepage.strip()
        if icon:
            icons.append((app, icon))
        apps.append(app)

    known_apps = {a["id"] for a in apps}
    home_file = read_toml(os.path.join(root, "home.toml"), problems) or {}
    home = {"featured": [], "rows": []}
    for i, item in enumerate(home_file.get("featured", [])):
        where = f"home.toml featured {i + 1}"
        if item.get("app") not in known_apps:
            problems.add(where, f"unknown app `{item.get('app')}`")
        home["featured"].append({"app": item.get("app"),
                                 "title": text_table(item.get("title"), where, "title", problems),
                                 "text": text_table(item.get("text"), where, "text", problems)})
    for i, row in enumerate(home_file.get("row", [])):
        where = f"home.toml row {i + 1}"
        missing = [a for a in row.get("apps", []) if a not in known_apps]
        if missing:
            problems.add(where, f"unknown apps: {', '.join(missing)}")
        if not row.get("apps"):
            problems.add(where, "`apps` is empty")
        home["rows"].append({"title": text_table(row.get("title"), where, "title", problems),
                             "apps": row.get("apps", [])})

    if problems:
        return problems

    os.makedirs(out_dir, exist_ok=True)
    for app, (origin, size, name) in icons:
        source = os.path.join(appstream_dir, "icons", origin, size, name)
        if not os.path.isfile(source):
            problems.add(f"apps/{app['id']}", f"icon {source} not found")
            continue
        if source.endswith(".png"):
            target = f"icon-{app['id']}.png"
            shutil.copyfile(source, os.path.join(out_dir, target))
        elif convert:
            target = f"icon-{app['id']}.png"
            result = subprocess.run([djxl, source, os.path.join(out_dir, target)], capture_output=True, text=True)
            if result.returncode != 0:
                problems.add(f"apps/{app['id']}", f"djxl failed: {result.stderr.strip()}")
                continue
        else:
            target = f"icon-{app['id']}.jxl"
            shutil.copyfile(source, os.path.join(out_dir, target))
        app["icon"] = target
    if problems:
        return problems

    catalog = {
        "format": 1,
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "appstream": stamp,
        "categories": categories,
        "home": home,
        "apps": apps,
    }
    with open(os.path.join(out_dir, "catalog.json"), "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--appstream", required=True)
    parser.add_argument("--sync", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--root", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    parser.add_argument("--no-convert", action="store_true")
    parser.add_argument("--djxl", default="djxl")
    args = parser.parse_args()
    problems = build(args.root, args.appstream, args.sync, args.out, not args.no_convert, args.djxl)
    if problems:
        for p in problems:
            print(p, file=sys.stderr)
        print(f"{len(problems)} problem(s); no catalogue written", file=sys.stderr)
        return 1
    with open(os.path.join(args.out, "catalog.json"), encoding="utf-8") as f:
        catalog = json.load(f)
    size = os.path.getsize(os.path.join(args.out, "catalog.json"))
    print(f"{len(catalog['apps'])} apps, {len(catalog['categories'])} categories, catalog.json {size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
