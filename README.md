# html-kb

I use this as a small local knowledge base for things I want to keep: saved HTML
pages, PDF files, screenshots and photos, and notes I write myself. It runs a
web server on this machine, stores everything in an SQLite file, and opens in a
normal browser tab. There is no account, no cloud service, and no internet
connection needed.

The source version runs on Python 3.10+ with the standard library and SQLite
(FTS5). On import the original file is copied to `data/articles/`; metadata and
the text for search go into SQLite. HTML, PDF, images, and notes are all viewed
in the same area on the material page.

## Running it

```bash
cd ~/html-kb

# import all HTML, PDF, and image files from a folder (recursive)
./kb import ~/Downloads/saved-pages

# start the web interface and the tray icon
./kb serve
```

Then open <http://127.0.0.1:8765>. The tray icon opens a menu where you can see
the current address, open it in the browser, change the port, and switch local
network access on or off.

A normal first run looks like this:

1. Open `Manage sections` on the home page and create the top-level sections
   and subsections you need.
2. Select a section on the home page. Subsections show up as filters inside
   that section.
3. Use `New note` to create a note. Enter a title, pick a section and tags,
   write the text in Umo Editor, and save it. Notes later open like any other
   material and have an `Edit` button.
4. Use `Add file` to upload HTML, PDF, JPG, or PNG files. You can select a
   section (including a subsection) and enter tags on that page before the
   upload starts. The same section and tags can be changed later on a card or
   on the material page.
5. Open `Settings` on the home page or in the top bar for the interface
   language, theme, section colors, server port, local network access, and the
   database storage folder.

A few features worth pointing out:

- **Sections and subsections.** There is one level of nesting. Sections and
  subsections are managed on `/sections`. On cards and material pages the
  section is selected from a grouped list (`Section / Subsection`), and
  `New section...` creates a top-level section. Two different sections may
  have subsections with the same name. Deleting a section also deletes its
  subsections; materials move to `Uncategorized`.
- **Importing files.** HTML, PDF, JPG, and PNG files can be imported from the
  command line or dragged into the web interface. Duplicates are checked by
  SHA-256 and skipped. On the `Add file` page, the chosen section and tags
  apply to every file in the upload; an existing duplicate gets the new
  section and the tags are appended.
- **Notes.** Notes use Umo Editor (Vue 3 + Tiptap) stored locally in
  `app/static/umo/`. A note has a title, section/subsection, and tags, and is
  saved as HTML. Images and files inserted into a note are kept inside that
  HTML as data URLs, with a 15 MB limit per file.
- **Attachments, links, and downloads.** Every material page has an `Attached
  files` block under the title: the `Attach file` button, a list of files, and
  a delete button for each file. Clicking an attachment downloads it. There is
  also a `Links and materials` block for links to other articles, documents,
  or images in the database, videos (YouTube or any HTTP(S) URL), and external
  links. Any article, PDF, image, or note can be downloaded as its source file
  from `/download/<id>` (the response uses `Content-Disposition: attachment`):
  there is a download button on cards, in search results, on the material
  page, and on `/open/<id>`.
- **Opening in a new tab.** `Open in new tab` opens `/open/<id>`. The top bar
  there has `Back to article`, `Home`, and `To section` (the article's section
  page, or `Uncategorized` for materials without a section), plus the title and
  the list of attachments with an `Add file` button. Below is the saved page,
  PDF, image, or note. I made this toolbar scroll with the page instead of
  staying fixed, so the content gets the full window when you scroll down.
- **Metadata.** HTML gets a title, source URL, site, description, and save
  date. PDF gets a title from its metadata (or the first text line or file
  name), page count, description from `Subject` or the start of the text, save
  date, and size. Images get a title from the file name, format (JPG/PNG),
  width and height, file size, and save date. Notes get a title,
  section/subsection, tags, Umo Editor HTML, and extracted text for search.
  Titles, tags, and sections are editable in the interface.

## Commands

```text
./kb [--data FOLDER] serve [--host ADDRESS] [--port PORT] [--no-tray] [--bg]
./kb [--data FOLDER] import FILE_OR_FOLDER [MORE ...]
./kb [--data FOLDER] list
./kb [--data FOLDER] stats
./kb [--data FOLDER] reindex
./kb [--data FOLDER] export [archive.zip]
./kb [--data FOLDER] import-zip archive.zip [--yes]
```

- `serve` starts the web interface and the tray icon. Address and port come
  from `~/.config/html-kb/settings.json` (initial values are `127.0.0.1` and
  `8765`). `--host` and `--port` override them for one run. `--no-tray`
  disables the tray icon.
- `serve --bg` starts the server in the background and detaches it from the
  terminal. The command prints the address, PID, log path, and PID file path,
  then exits. The process creates its own session and ignores SIGHUP, so it
  keeps running after the terminal closes. PID and log are in
  `~/.local/state/html-kb/serve.pid` and `~/.local/state/html-kb/serve.log`
  (`$XDG_STATE_HOME/html-kb`). Stop it with
  `kill $(cat ~/.local/state/html-kb/serve.pid)`. The short forms `./kb --bg`
  and `./html-kb-*.AppImage --bg` mean the same as `serve --bg`.
- `import` recursively imports `.html`, `.htm`, `.pdf`, `.jpg`, `.jpeg`, and
  `.png` files from one or more paths. A file whose SHA-256 already exists in
  the database is skipped, so importing the same folder again is safe.
- `list` prints the materials, `stats` prints counts and total size, and
  `reindex` rebuilds the FTS index (useful after manual database edits).
- `export [archive.zip]` writes a ZIP archive. Without a path it creates
  `kb-archive-YYYYMMDD-HHMMSS.zip` in the current folder.
- `import-zip archive.zip [--yes]` imports a ZIP archive and replaces the
  current database. Without `--yes` it asks for confirmation.

The default database folder is `./data` next to the application. `--data` and
the `KB_DATA` environment variable change it.

PDF text extraction uses `pdfinfo` and `pdftotext` from `poppler-utils` when
they are installed:

```bash
sudo apt install poppler-utils   # optional: pdfinfo, pdftotext
```

If they are not installed, the included `pypdf` engine handles metadata, page
count, and text. Viewing a PDF does not depend on poppler.

## Settings, storage, and the tray

The `Settings` page (`/settings`) is available from the home page and the top
navigation. Theme, language, section colors, and database path are stored in
`~/.config/html-kb/settings.json` (or
`$XDG_CONFIG_HOME/html-kb/settings.json`; `KB_CONFIG` overrides the path).

- **Language:** Russian or English. On the very first run, before a settings
  file exists, the interface is English. The selected language is saved and
  used on later launches. The pages, the `/open/<id>` toolbar, PDF and image
  viewers, the note editor shell, tray menu, notifications, and dynamic
  messages and confirmations are translated.
- **Theme:** light or dark, applied to the pages, viewers, and `/open/<id>`.
- **Section colors:** a color for each section, subsection, and
  `Uncategorized`. It colors the dot, the section button border/highlight on
  the home page, the active subsection, and the section heading. Picking the
  default color removes the override.
- **Server settings:** current local and network addresses, port, and local
  network access. Under `./kb serve` changes apply immediately: the server
  restarts and the page opens at the new address; the tray menu updates too.
  If a bare `KBHTTPServer` is used without the dynamic controller, the values
  are saved and take effect on the next start.
- **Database storage:** shows the current folder with `kb.sqlite3`,
  `articles/`, and `files/`. A new or empty folder becomes the new database
  location and the current database is moved there. If the folder already has
  `kb.sqlite3`, the app connects to that database instead. The path is saved
  and used on later starts; `--data` and `KB_DATA` still override it.

The tray icon (StatusNotifierItem) has this menu:

- `Current: http://127.0.0.1:<port>/`, plus `On network: http://<IP>:<port>/`
  for each network interface when local network access is on;
- `Open in browser`;
- `Change port (currently ...)...` — asks for a port from 1 to 65535, checks
  that it is free, restarts the server, and saves it;
- `Local network access: enabled/disabled` — switches the bind address between
  `127.0.0.1` (this computer) and `0.0.0.0` (local network);
- `Exit` — stops the server and removes the icon.

In the source checkout the tray uses GTK 3 (`python3-gi`) and
`libayatana-appindicator3`. If those are missing, it falls back to a standalone
StatusNotifierItem written in Python (`jeepney` in `app/vendor`) over the
session D-Bus. In that fallback, the port item opens the settings page in the
browser; `zenity`, `kdialog`, and `notify-send` are optional. Without a
graphics session or D-Bus, the server still runs in the terminal.

## Viewing PDFs and images

PDF files open in the same viewer as HTML pages, with the same outer toolbar
and `Open in new tab` button. Inside `/view/<id>` a local page uses PDF.js 3.11
from `app/static/pdfjs/` (Apache-2.0); PDF.js reads the original file from
`/raw/<id>` and draws pages on `<canvas>`. The toolbar has previous/next page,
`1 / N`, zoom out (`-`), current zoom, zoom in (`+`), and `Fit width`. Pages are
continuous and the default zoom fits the window width. The source PDF is still
available at `/raw/<id>` as `application/pdf` with
`Content-Disposition: inline`, for example for the browser's own PDF viewer.

JPG/PNG files are identified by signature (`FF D8 FF` for JPEG, `89 50 4E 47`
for PNG), so a renamed file with a wrong extension still imports correctly,
while a non-image with a `.jpg`/`.png` name is rejected. Width and height come
from the file headers (PNG IHDR, JPEG SOF) without third-party libraries and
show on the card, in search results, and on the page. The image viewer at
`/view/<id>` (`image_viewer.js` + `image_viewer.css`) centers the image on the
same light background as the PDF viewer. Its toolbar has `-`, current zoom,
`+`, `Fit`, and `1:1`; zoomed images scroll, resizing recalculates `Fit`, and
small images are not enlarged above 100%. The source image is at `/raw/<id>`
with `image/jpeg` or `image/png` and `Content-Disposition: inline`.

Image text is not indexed. Search covers image titles and tags, and section
filters, links, and attachments work normally. Tags are set in the `Tags` field
on the image page, separated by commas (for example `schemas, servers,
infrastructure`).

## How the AppImage build works

`build_appimage.sh` builds one executable file:

```bash
cd ~/html-kb
./build_appimage.sh
# result: dist/html-kb-x86_64.AppImage (or dist/html-kb-aarch64.AppImage)
```

The script needs `tar` and `curl` or `wget`; it does not need system Python.
On the first build it downloads `appimagetool` and a portable Python 3.12 from
python-build-standalone into `~/.cache/html-kb-build/`. `PYTHON_URL`,
`PYTHON_VERSION`, and `PYTHON_RELEASE` change the Python download, and
`OUTPUT_DIR=/path ./build_appimage.sh` changes the output folder.

The AppImage contains the Python 3.12.16 interpreter, standard library, SQLite,
SSL, ctypes, `pypdf`, and `jeepney`, plus `kb.py`, `app/` (including PDF.js,
Umo Editor, CSS, JS, and icons), `AppRun`, the `.desktop` file, and the icon.
It does not include `data/` or a database; the build script stops if it finds
one in the AppDir. System Python, pip packages, `poppler-utils`, GTK,
PyGObject, `libayatana-appindicator3`, `zenity`, and `notify-send` are not
needed on the target machine.

The AppImage needs Linux x86_64 (build aarch64 separately) with glibc and a
browser. The tray icon needs a session D-Bus and a StatusNotifier host (Waybar
or a panel); without one the server runs without an icon. Mounting needs
`fusermount`; without FUSE use `--appimage-extract-and-run`.

The database is kept outside the image. On first launch it is created in
`~/.local/share/html-kb/` (`$XDG_DATA_HOME/html-kb`) with `kb.sqlite3`,
`articles/`, and `files/`. Sections, subsections, articles, notes, tags, and
tag assignments live in SQLite. Settings are in
`~/.config/html-kb/settings.json`, and the icon cache is in
`~/.cache/html-kb/`. To use another folder, set `KB_DATA`, pass `--data`, or
choose it in `Settings` > `Database storage`.

Start it with `./dist/html-kb-x86_64.AppImage` (no arguments starts `serve`
with the tray icon). Normal commands work too: `... import file.html`,
`... serve --port 9000`, `... serve --bg`, `... --bg`, `... list`,
`... export`. The first launch creates an empty database; an existing database
can be moved to `~/.local/share/html-kb/`, selected in `Settings` > `Database
storage`, or imported as a ZIP archive through the web interface. In the
AppImage the tray uses the bundled `jeepney` item: `Settings...` and
`Change port...` open the settings page in the browser, and the local network
item works directly from the menu. Without FUSE, run
`./dist/html-kb-x86_64.AppImage --appimage-extract-and-run`.

## Code layout and details

```text
html-kb/
|-- kb                  # launcher
|-- kb.py               # CLI
|-- note-editor/        # note editor sources (Vue 3 + Umo Editor)
|   |-- src/            # NoteEditor.vue, main.js, note-editor.css
|   |-- scripts/        # copy Umo external assets
|   |-- package.json / package-lock.json
|   `-- vite.config.js
|-- app/
|   |-- extract.py      # HTML parsing: title, URL, description, text
|   |-- pdfextract.py   # PDF: pdfinfo + pdftotext or pypdf fallback
|   |-- imageextract.py # JPEG/PNG: signature, dimensions from headers
|   |-- importer.py     # HTML/PDF/JPEG/PNG import and SHA-256 deduplication
|   |-- archive.py      # ZIP archive export/import (manifest.json + files)
|   |-- stemming.py     # tokenization and Snowball stemming (ru/en)
|   |-- search.py       # FTS5 index, queries, highlighted snippets
|   |-- store.py        # SQLite: articles, sections, links, files
|   |-- settings.py     # port, network, theme, language, section colors, data folder
|   |-- i18n.py         # HTML/JS localization (ru/en), /i18n.js
|   |-- i18n_catalog.py # English string catalog and template rules
|   |-- sni.py          # standalone StatusNotifierItem tray with jeepney
|   |-- desktop.py      # tray, port/network restart, dialogs, notifications
|   |-- web.py          # HTTP server and HTML interface (stdlib)
|   |-- static/         # style.css, app.js
|   |   |-- pdf_viewer.css / pdf_viewer.js     # PDF viewer
|   |   |-- image_viewer.css / image_viewer.js # image viewer
|   |   |-- open_header.js                     # /open/<id>: attachments and header scroll
|   |   |-- tray-icon.png                      # system tray icon
|   |   |-- tray-icon-*.argb                   # SNI icon pixmaps
|   |   |-- app-icon.png                       # 256 x 256 AppImage icon
|   |   |-- pdfjs/      # PDF.js 3.11 + cmaps + standard_fonts (Apache-2.0)
|   |   `-- umo/        # Umo Editor: note-editor.js/.css + external/
|   `-- vendor/
|       |-- snowball/   # Snowball stemmers (BSD-3-Clause, see COPYING)
|       |-- pypdf/      # pypdf PDF text extraction (BSD-3-Clause)
|       `-- jeepney/    # jeepney Python D-Bus for the tray (MIT)
|-- build_appimage.sh   # builds dist/html-kb-<arch>.AppImage (no data/)
|-- dist/               # built AppImage
|-- data/               # created on first launch in source mode (AppImage: ~/.local/share/html-kb)
|   |-- kb.sqlite3      # metadata, text, links, FTS index
|   |-- articles/       # source copies: sha256.html/.pdf/.jpg/.png and note-*.html
|   `-- files/          # attachments uploaded through the interface
`-- README.md
```

The `articles` table has `format` (`html`, `pdf`, `image`, or `note`),
`page_count`, `image_width`, `image_height`, and `note_content`. For a note,
`articles/` holds the ready HTML document used for viewing and archiving, while
`note_content` holds the editable content for Umo Editor. `categories` has
`parent_id` for one level of subsections with `ON DELETE CASCADE`. On startup
the app updates an old database schema and keeps sections and material
assignments.

HTML import strips `<script>`, `<style>`, `<noscript>`, `<svg>`, and similar
tags from the extracted text. The title comes from `og:title`, `<title>`, or
the first `<h1>`. The source URL comes from `rel="canonical"`, `og:url`,
`<base href>`, or a `saved from url` comment. The importer detects the
encoding: UTF-8, meta charset, or cp1251.

The note editor sources are in `note-editor/`; the built files in
`app/static/umo/` are already in the repository and do not need Node.js. After
editing the editor source, rebuild with
`cd note-editor && npm ci && npm run build` (needs Node.js, npm, and internet
access for dependencies).

### Search

- FTS5 table `articles_fts` stores `title_stem`, `text_stem`, and `tags_stem`.
- Queries and documents (HTML, PDF, note text, image titles, and tags) go
  through the stemmer.
- Multiple words are combined with AND; title and tag matches weigh more than
  text matches.
- The section filter includes subsections, and results show the label
  `Section / Subsection`.
- If FTS returns nothing, a substring search is used.
- Results are limited to 100 and sorted by relevance.

### ZIP backup

On the `Manage sections` page, `Database backup` has `Download ZIP` and
`Import ZIP...` buttons.

- `Download ZIP` starts a background export (`POST /api/archive/export/start`),
  shows stages and a progress bar, then downloads the archive from
  `/archive/export/<job_id>/download`. The direct `GET /archive/export` link
  works without JavaScript.
- `Import ZIP...` asks for confirmation, uploads the archive (upload progress is
  shown from XHR data), then starts the background import. On success it
  replaces the database and reloads the page with a message; on failure the
  current database is unchanged and the failed stage is marked red with the
  error text.

Stages: export runs `Preparing file list`, `Packing files into archive` (file i
of N, X MB of Y MB), `Finalizing archive`, `Done`. Import runs `Uploading
archive`, `Validating archive`, `Extracting and verifying SHA-256` (file i of
N, X MB of Y MB), `Building database and search index` (i of N materials),
`Replacing current database`, `Done`.

`GET /api/archive/jobs/<job_id>` returns task status. Only one archive
operation runs at a time. Task data is kept in server memory, and a finished
export stays downloadable for one hour.

The archive layout is:

```text
kb-archive-....zip
|-- manifest.json                  # metadata as indented UTF-8 JSON
|-- articles/<stored_name>         # copies of HTML/PDF/JPG/PNG materials
`-- files/<stored_name>            # uploaded attachments
```

`manifest.json` contains:

- `format: "html-kb-archive"`, `version: 1`, `exported_at`, `counts`;
- `sections`: tree of top-level sections with `subsections`;
- `categories`: `id`, `name`, `parent_id`, `position`;
- `articles`: `id`, `title`, `original_name`, `stored_name`, `file_hash`,
  `format`, `page_count`, image dimensions, `source_url`, `site`,
  `description`, `saved_at`, `imported_at`, `file_size`, `category_id`,
  `section`, `subsection`, `tags`, `text`, `text_length`, `note_content`;
- `attachments`: `id`, `article_id`, `original_name`, `stored_name`, `mime`,
  `size`, `uploaded_at`;
- `links`: `id`, `article_id`, `kind` (`article`, `video`, `file`, `web`),
  `title`, `url`, `target_article_id`, `file_id`, `created_at`.

Import checks the archive format and version, paths (path traversal), links
between entities, file existence, and the SHA-256 of every material file. It
builds the new database in a temporary folder (SQLite, `articles/`, `files/`,
and a rebuilt FTS index) and replaces `data/` only after the build succeeds; an
error leaves the current database untouched. Section, material, link, and
attachment IDs are kept, so links and attachments point to the same entities
after import. Import replaces sections, subsections, materials, tags, links,
attachments, and files with the archive contents.

CLI examples:

```bash
./kb export ~/backups/kb-$(date +%F).zip
./kb import-zip ~/backups/kb-2026-12-23.zip --yes
```

Without `--yes`, `import-zip` asks for confirmation. Copying `data/` with
`cp -a data ~/backups/...` is still a complete snapshot.

## Known limitations

- There is no authentication. I would not expose the port directly to the
  internet; use a local or trusted network, or put a reverse proxy with
  authentication in front of it.
- Scripts in saved HTML pages do not run. If a page needs JavaScript to display,
  open the original file in a browser. SingleFile pages import as one HTML
  file; older "Web page, complete" saves with a `_files` folder do not bring
  that folder along, so re-save them with SingleFile.
- Links, tags, and files are stored in the database as records attached to a
  material. The original HTML or PDF file is not changed.
- Search covers HTML text, the PDF text layer, and image titles and tags. It
  does not search inside attachments or image pixels.
- There is no OCR for images or scanned PDFs; a PDF without a text layer still
  opens and is found by title, tags, and description, but not by its text.
- EXIF metadata is not read from images. The date comes from the file mtime;
  author, camera, and geolocation are not extracted.
- Password-protected PDFs import, but without the password text is not
  extracted and the built-in viewer may not open them; the `Open in new tab` /
  browser PDF viewer is the fallback.
- PDF text extraction uses `poppler-utils` or the included `pypdf` engine; PDF
  viewing uses PDF.js and does not need poppler.
- Umo Editor itself uses English (`en-US`) because the package has no Russian
  locale. The note editor shell (title, section, tags, buttons, statuses, and
  the "Start writing a note..." placeholder) follows the chosen interface
  language. A note stores inserted images/files as data URLs, each limited to
  15 MB, so large attachments increase the size of the database and ZIP
  archive. A note can be opened as HTML in a new tab and edited with `Edit`.
- ZIP import replaces the whole database; export first if the current state is
  needed. Only `html-kb-archive` version 1 archives from this app are accepted.

## Licenses

The project is licensed under GPL-3.0; see `LICENSE`.

Bundled third-party components and licenses:

- `snowball` in `app/vendor/snowball/` — BSD-3-Clause (`COPYING`), from
  [snowballstemmer](https://snowballstem.org/);
- `pypdf` in `app/vendor/pypdf/` — BSD-3-Clause (`LICENSE`);
- `jeepney` in `app/vendor/jeepney/` — MIT (`LICENSE`);
- PDF.js 3.11.174 in `app/static/pdfjs/` — Apache-2.0 (`LICENSE`), from
  [PDF.js](https://mozilla.github.io/pdf.js/);
- Umo Editor 11.1.1 in `app/static/umo/` — MIT
  (`LICENSE-UMO-EDITOR`), from [Umo Editor](https://github.com/umodoc/editor);
  its external resources in `app/static/umo/external/` include KaTeX, Mermaid,
  ECharts, Plyr, and other libraries with their own licenses.
