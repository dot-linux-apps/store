# Dot Store catalogue

The applications the Dot Store shows, chosen by Dot. Dot does not write these applications and
hosts none of their files: they are the packages of Arch Linux (core, extra, multilib), built and
kept up to date by Arch and downloaded from Arch's mirrors. This repository says **which** of them
the store shows, in which category, what the home page features, and adds Dot's own short notes.

A workflow turns it into one file, `catalog.json` (about 90 KB), plus the icons, published as the
[`catalog` release](https://github.com/dot-linux-apps/store/releases/tag/catalog). The store downloads
that file; installing and updating go through `dot-update`, like the rest of the system.

## Layout

```
apps/<id>/app.toml     one folder per application
later/<id>/app.toml    chosen but held back (not read by the builder)
categories.toml        the categories of the sidebar, in order
home.toml              the Discover page: featured cards, then rows
tools/build-catalog.py builds catalog.json and checks everything
tools/test_build_catalog.py
tools/ci-build.sh      what the Catalog workflow runs in an Arch container
```

## An application

`apps/neovim/app.toml` (and the same for any package):

```toml
package = "neovim"        # the pacman package
category = "develop"      # an id from categories.toml
name = { en = "Neovim" }  # optional: replaces AppStream's name
summary = { id = "..." }  # optional: adds or replaces a text; English may come from AppStream
note = { en = "...", id = "..." }   # optional: Dot's note
```

| Key | | |
|---|---|---|
| `package` | required | The package in core, extra, multilib or dot-apps ([dot-linux-apps/packages](https://github.com/dot-linux-apps/packages): developers' own signed packages, such as the Craft Apps) |
| `category` | required | One of `categories.toml` |
| `component` | when the package has several applications | The AppStream id to show (for example `libreoffice-startcenter.desktop`) |
| `name`, `summary` | optional; required without AppStream data | `{ en = "...", id = "..." }`, replaces AppStream's text |
| `note` | optional | Dot's own short note, shown on the application page |
| `proprietary` | when the licence is not a known free licence | `true` shows the *Proprietary* label |

The rest comes from Arch's AppStream data (`archlinux-appstream-data`): the name and summary in
English and Indonesian when translated, the description, screenshots, icon, developer, licence,
homepage. The version and the sizes are not in the catalogue: the store reads them from the local
pacman database, so they are never stale. The folder name is the application's id in the store
(lower case letters, digits and `-`).

## Adding an application

1. The package must be in Arch's core, extra or multilib. The AUR is not used: its packages are
   built on the user's machine and nobody reviews them. An important application missing from Arch
   is packaged by Dot in the `nightly` repository of `dot-linux/arch` first.
2. Add `apps/<id>/app.toml` and run the check (below).
3. Try it on Dot: it installs, opens, its file dialogs work, its icon shows in the launcher and the
   Dock. Say what you tried in the pull request.

## Checking and building

On any machine with Python 3.11 or newer:

```sh
python3 -I tools/test_build_catalog.py
```

Building needs Arch's data; on Arch with multilib enabled and `archlinux-appstream-data` installed:

```sh
python3 -I tools/build-catalog.py --appstream /usr/share/swcatalog --sync /var/lib/pacman/sync --out out
```

Every problem is listed (unknown package, ambiguous component, unknown category, a licence that
needs review, a home page entry that does not exist) and nothing is written while there is one.
Elsewhere, `tools/ci-build.sh` does the same inside an `archlinux` container. The icons of the
AppStream data are JPEG XL; the build converts them to PNG with `djxl` (`--no-convert` keeps them).

The **Catalog** workflow (manual) runs the tests and the build; with `publish` it replaces the files
of the `catalog` release.

## Licence

The files of this repository: BSD-3-Clause, see [LICENSE](LICENSE). The published catalogue also
carries metadata and icons taken from each application's AppStream data, under the licences their
projects give them; names and icons are the projects' own and may be trademarks.
