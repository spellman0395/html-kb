# Knowledge Base for HTML Pages, PDFs, Images and Notes

A local application for organizing articles saved with **SingleFile**, **PDF documents**,
**JPEG/PNG images** and your own **notes** (the Umo Editor): a home page with knowledge
areas, full-text search with Russian and English word forms, tags and links to other
materials. It runs on Debian without third-party Python packages and without internet
access.

Original files are never modified: on import they are copied to `data/articles/`, while
metadata and search text are stored in SQLite. HTML pages, PDFs, images and notes open in
a single built-in viewer on the article page.

## Features

- **Home page — a catalog organized by knowledge areas.** At the top is a list of
  top-level sections with counters; clicking a section opens its materials together with
  the materials of its subsections. Subsections are shown as compact filters only inside
  the selected section — the home page and article cards stay clean. The
  **⚙ Manage sections** button opens a dedicated page for managing sections and
  subsections.
- **Sections and subsections.** One level of nesting: each section can have subsections.
  Management (create, rename, delete) is on the `/sections` page. On cards and on the
  article page, the section is selected from a grouped list (`Section / Subsection`);
  a new top-level section can also be created there. Subsections with the same name in
  different sections are allowed. Deleting a section also deletes its subsections, and
  materials move to **Uncategorized**.
- **HTML, PDF and image import.** From the command line (a folder) or by dragging files
  into the web interface. Supports `.html`, `.htm`, `.pdf`, `.jpg`, `.jpeg`, `.png`;
  content duplicates are detected by SHA-256 and skipped. On the **+ Add file** page you
  can pre-select a section (including a subsection) and enter tags — they are applied to
  all files in the upload; for existing duplicates the selected section is updated and
  tags are appended.
- **Notes with Umo Editor.** The home page has a **+ New note** button that opens the
  full Umo Editor (Vue 3 + Tiptap), bundled locally in `app/static/umo/`. A note gets a
  title, section/subsection and tags, is saved as HTML and behaves like any other
  material afterwards: a card in its section, full-text search, tags, links and
  attachments, ZIP export, deletion. The note page has an **✎ Edit** button that reopens
  it in Umo Editor. Images/files inserted into a note are stored inside its HTML as data
  URLs (15 MB per file limit), so the note remains self-contained.
- **Full-text search.** The title, tags and all text of HTML pages and PDFs are indexed.
  Russian and English word forms are handled (Russian words are matched across
  grammatical cases, and English `book` matches `books`). Matching text is highlighted in
  snippets, and results can be filtered by section.
- **Tags for images.** JPG/PNG files are imported as full-fledged materials: they can be
  assigned a section, tags and a title, and links and files can be attached to them.
  Search finds images by title and tags (including word forms). Image contents are not
  recognized (no OCR), so tags are the main way to make them discoverable.
- **Unified viewing of HTML, PDFs, images and notes.** Everything opens in the same
  block on the article page, with the same outer toolbar and **Open in new tab**
  button:
  - HTML page — preserving its layout and images;
  - PDF — built-in PDF.js viewer: pages, zoom, **Fit width**;
  - image — built-in viewer: fit to window, zoom `−` / `+`, **Fit**, `1:1`, pixel
    dimensions;
  - note — neatly rendered text in its own HTML wrapper with an **✎ Edit** button.
- **ZIP archive export and import.** On the **⚙ Manage sections** page there is a
  **Database backup** block: the **Download ZIP** button exports all files and
  `manifest.json` with information about sections, subsections, tags, links, attachments
  and article text. The **Import ZIP…** button uploads such an archive and **completely
  replaces the current database** (sections, subsections, materials, tags, links,
  attachments and files). The CLI also provides `./kb export` and `./kb import-zip`.
- **Downloading articles.** Any article, PDF, image or note can be downloaded as its
  original file via `/download/<id>` (`Content-Disposition: attachment`):
  - the **⬇** button on a material card and in search results (including note cards);
  - the **Download ↓** button on the article page and on the `/open/<id>` page.
- **Attached files.** On any material page (HTML, PDF, image, note), right below the
  title there is a separate **Attached files** block with an **📎 Attach file** button
  and a list of attachments. You can upload several files at once; every list item is
  clickable and downloads the file (there is also a delete button).
- **Links and materials inside an article.** You can add:
  - links to other articles, documents and images in the database;
  - videos (YouTube and any http(s) links);
  - external links.
- **Viewing in a new tab with attachments.** The **Open in new tab ↗** button on a card,
  in search and on the article page opens `/open/<id>`: at the top there is a toolbar
  with **← Back to article**, **Home** and **To section** buttons (the latter opens the
  article's section page, or **Uncategorized** for materials without a section), the
  title and the list of attached files (each item downloads on click, with an **📎 Add
  file** button next to them); below is the saved page/PDF/image/note itself. The toolbar
  is not pinned: when you scroll the content it scrolls away with the top of the page,
  freeing the whole screen.
- **Metadata:**
  - HTML — title, source URL, site, description, save date;
  - PDF — title from metadata (or the first line of text / file name), page count,
    description (Subject or beginning of text), save date, size;
  - image — title from the file name, format (JPG/PNG), width and height in pixels,
    file size, save date;
  - note — title, section/subsection, tags, Umo Editor HTML content and the text
    extracted from it for search.
  The title, tags and section can be edited in the interface.
- **Viewing security:** scripts inside saved HTML pages are disabled (sandbox + CSP).
  PDFs are rendered by PDF.js onto a canvas; JavaScript execution from PDFs is disabled
  (`isEvalSupported: false`). Images are served only as `image/jpeg` / `image/png` with
  `X-Content-Type-Options: nosniff`. Note HTML is sanitized on save to remove
  `<script>`/`<iframe>`/event handlers and `javascript:` links, and is viewed in a
  sandboxed area just like regular HTML pages.
- **Settings page (`/settings`).** The **⚙ Settings** button is available on the home
  page and in the top navigation. There you can:
  - choose the **interface language — Russian or English** (on the first launch, before
    settings are saved, **English** is used; the selected language is stored in
    `settings.json` and used on subsequent launches). The application pages (home,
    search, add files, sections, settings, materials), the `/open/<id>` header, PDF/image
    viewers, the note editor shell, tray menu, notifications and dynamic
    messages/confirmations are translated; the choice is saved in `settings.json` and
    applied immediately;
  - choose a **light or dark theme** for the whole interface (home, search, material
    pages, settings, sections, PDF/image viewers and the `/open/<id>` header);
  - set the **highlight color of each section and subsection button** (and for
    **Uncategorized**): the dot color, the border/highlight of the section button on the
    home page, the active subsection and the section heading. Colors are picked with a
    color picker, saved and applied immediately; choosing the default color again
    removes the override;
  - manage **all server settings from the tray** on the same page: see the current
    address (local, and network addresses when local network access is enabled), change
    the port and enable/disable local network access. When started via `./kb serve`,
    changes apply immediately: the server restarts, the page opens at the new address
    and the tray menu is updated. If the server runs without a dynamic controller (for
    example, directly via `KBHTTPServer`), settings are saved and applied after a
    restart;
  - configure the **database storage location** (**Database storage** section): it shows
    the current path to the folder containing `kb.sqlite3`, `articles/` and `files/`.
    If you specify a new non-existent or empty folder, the current database is moved
    there; if the folder already contains `kb.sqlite3`, the app connects to that existing
    database. The path is saved in `settings.json` and used on subsequent launches (it
    can be overridden by `--data` / `KB_DATA`).
  The theme, language, section colors and database storage location are stored in the
  same `~/.config/html-kb/settings.json`.
- **System tray icon and server settings.** When `./kb serve` starts, a blue **K** icon
  appears in the system tray (StatusNotifierItem). Clicking it opens a menu:
  - **Current: http://127.0.0.1:<port>/** — the address the app is currently running
    at; when local network access is enabled, **On network: http://<IP>:<port>/** lines
    are added below for every network interface;
  - **Open in browser** — opens the current address in the default browser;
  - **Change port (currently …)…** — prompts for a new port (1–65535), verifies that it
    is free, restarts the server on it and saves the setting;
  - **Local network access: enabled/disabled** — switches the server binding between
    `127.0.0.1` (this computer only) and `0.0.0.0` (access from the local network);
  - **Exit** — gracefully stops the server and removes the icon.
  Settings (port, network mode, theme, language and section colors) are stored in
  `~/.config/html-kb/settings.json` (or `$XDG_CONFIG_HOME/html-kb/settings.json`,
  overridden by the `KB_CONFIG` variable) and applied on the next launch. The
  `./kb serve --port N --host H` flags override settings for one run; `--no-tray`
  disables the tray icon. In the source build the tray uses GTK 3 (`python3-gi`) +
  `libayatana-appindicator3`, and if they are unavailable it falls back to a standalone
  StatusNotifierItem written in pure Python (`jeepney`, bundled in `app/vendor`) over the
  system session D-Bus. In standalone mode the port dialog opens the settings page in
  the browser; `zenity`/`kdialog` and `notify-send` are optional. If there is no graphics
  session or D-Bus, the server simply runs in the terminal as before.
- **Minimal dependencies:** Python 3.10+ and built-in SQLite with FTS5. PDF text
  extraction uses `pdfinfo`/`pdftotext` from `poppler-utils` when available; if not, a
  built-in pure-Python `pypdf` engine is used (`app/vendor/pypdf`). PDF.js, Snowball
  stemmers (`app/vendor/snowball`) and the bundled Umo Editor note editor live locally
  in `app/static/`. In the AppImage everything needed, including the Python interpreter,
  is bundled.

## Quick Start

```bash
cd ~/html-kb

# 1. Import all HTML, PDF and image files from a folder (recursively)
./kb import ~/Downloads/saved-pages

# 2. Start the application
./kb serve
```

Open <http://127.0.0.1:8765>. A blue **K** icon appears in the system tray; its menu lets
you view the current address, open it in the browser, change the port and enable or
disable local network access.

Next steps:

1. Click **⚙ Manage sections** on the home page. On the management page create
   top-level sections and subsections inside them.
2. Click a section in the list at the top to open its materials. Inside a section you
   can filter cards by subsection. A section or subsection is selected from the grouped
   list on a card or on the article page; the **＋ New section…** item creates a top-level
   section. Tags are set on the article page.
3. To create a note, click **+ New note** on the home page (if a section is open it is
   pre-selected automatically). Enter a title, optionally choose a section and tags,
   write the text in Umo Editor and click **Save**. The note can later be opened like
   any other material and edited with the **✎ Edit** button.
4. Click **⚙ Settings** on the home page (or in the top navigation) to choose the
   interface language (Russian/English), light or dark theme, section button highlight
   colors, and to change the port and local network access — the same settings as in the
   tray menu.
5. To upload an HTML file, PDF or image, click **+ Add file** in the top right: choose a
   section (including a subsection), optionally enter comma-separated tags and drag the
   files into the upload area. The same section and tags can also be assigned later on
   the article page or on the card.
6. Open a material: HTML, PDF, image or note appears in the unified built-in viewer. In
   the **Attached files** block at the top you can attach files; below, in the **Links
   and materials** block, related articles, videos and external links are added.
7. For images, assign tags (for example `schemas`, `servers`, `infrastructure`) — this
   is how images are found through search.
8. Search using the search bar at the top or the large search field on the home page.
9. For a backup, open **⚙ Manage sections** → **Download ZIP**. Importing an archive
   from the same block completely replaces the current database with the archive
   contents.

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

- `serve` — start the web interface and the tray icon. By default the address and port
  come from `~/.config/html-kb/settings.json` (initially `127.0.0.1:8765`); `--host` and
  `--port` override them for the current run, `--no-tray` disables the tray icon.
- `serve --bg` — start the server in the background, detached from the terminal: the
  command immediately prints the address, PID, log path and PID file path and returns
  control, while the application keeps running after the terminal is closed (a new
  session is created and SIGHUP is ignored). PID and log:
  `~/.local/state/html-kb/serve.pid` and `~/.local/state/html-kb/serve.log`
  (`$XDG_STATE_HOME/html-kb`). To stop: `kill $(cat ~/.local/state/html-kb/serve.pid)`.
  The short form `./kb --bg` (and `./html-kb-*.AppImage --bg`) is equivalent to
  `serve --bg`.
- `import` — recursively import `.html`, `.htm`, `.pdf`, `.jpg`, `.jpeg`, `.png`; you
  can pass several paths. Files already imported (matching SHA-256) are skipped.
  Re-importing is safe.
- `list` — print materials to the console.
- `stats` — show the number of materials (including PDFs and images), sections, links
  and total size.
- `reindex` — rebuild the FTS index (for example, after manually modifying the DB).
- `export [archive.zip]` — export the database to a ZIP archive (by default creates
  `kb-archive-YYYYMMDD-HHMMSS.zip` in the current folder).
- `import-zip archive.zip [--yes]` — import a ZIP archive, completely replacing the
  current database. Without `--yes` the command asks for confirmation.

The default database folder is `./data` next to the application; it can be changed with
`--data` or the `KB_DATA` environment variable.

PDF text extraction uses `poppler-utils` when installed (usually already present on
Debian); if it is missing, the bundled `pypdf` fallback is used, so no system package is
strictly required:

```bash
sudo apt install poppler-utils   # optional: pdfinfo, pdftotext
```

## PDF and Image Viewing

### PDF

- Viewing is built into the same block as HTML: the same outer toolbar, the same height
  and the **Open in new tab** button.
- Inside `/view/<id>`, PDFs are served by a local viewer page based on **PDF.js 3.11**
  (bundled in `app/static/pdfjs/`, Apache-2.0). PDF.js fetches the original file from
  `/raw/<id>` and renders pages onto `<canvas>` elements.
- Its own toolbar: `‹ 1 / N ›`, `− 100% +`, **Fit width**. Pages flow continuously,
  white sheets on the application's light background. The default zoom fits the window
  width.
- The **Open in new tab** button opens `/open/<id>` — a page with the attachments toolbar
  and the built-in PDF viewer. For the browser's native viewer (text search, printing),
  the PDF is still directly available at `/raw/<id>` as `application/pdf`
  (`Content-Disposition: inline`).
- On import, PDF text is extracted with `pdftotext -layout` into the shared full-text
  index; the title and page count come from `pdfinfo`. If poppler is unavailable, the
  bundled `pypdf` engine extracts metadata, page count and text instead.

### JPG/PNG Images

- The format is detected from the file signature (JPEG `FF D8 FF`, PNG
  `89 50 4E 47…`), so a renamed file with the wrong extension still imports correctly,
  while a file with a `.jpg`/`.png` extension that is not actually an image is rejected
  with an error.
- Pixel dimensions are read from the file headers themselves (PNG IHDR, JPEG SOF)
  without third-party libraries. They are shown on the card, in search results and on
  the article page.
- The viewer (`/view/<id>`, `image_viewer.js` + `image_viewer.css`) displays the image
  centered on the same light background as the PDF viewer, with a toolbar: `−`, current
  zoom, `+`, **Fit** (fit entire image), `1:1` (actual size). When zoomed in, the image
  scrolls; when the window is resized, **Fit** is recalculated. Small images are not
  scaled above 100%.
- The **Open in new tab** button opens `/open/<id>` (built-in viewer with the
  attachments toolbar); the original file with the correct `Content-Type`
  (`image/jpeg` or `image/png`) and `Content-Disposition: inline` is available at
  `/raw/<id>`.
- **Tags and search.** Image text is not indexed. Title and tags go into FTS; the
  section filter and regular links/attachments also work. Tags are set in the **Tags**
  field on the image page (comma-separated), for example: `schemas, servers,
  infrastructure`.
- **EXIF metadata is not parsed**: the date comes from the file's mtime; author, camera
  and geotags are not extracted, and there is no OCR for text inside images. If needed,
  those details can be added manually to the title/tags.

### PDF Limitations

- **Scans without a text layer** (page images) are not recognized (no OCR): such a PDF
  opens and is searchable by title, tags and description, but not by its internal text.
- **Password-protected PDFs**: they import, but without the password text is not
  extracted and the built-in viewer may fail to open the document — use the
  **Open in new tab** link / browser viewer in that case.

## Building the AppImage

The project root contains `build_appimage.sh`, which builds the application into a single
executable AppImage:

```bash
cd ~/html-kb
./build_appimage.sh
# result: dist/html-kb-x86_64.AppImage (for aarch64 — dist/html-kb-aarch64.AppImage)
```

The script needs `tar`, `zcat`/`tar -z` and `curl`/`wget` (no system Python is needed).
On the first build it downloads into the `~/.cache/html-kb-build/` cache: `appimagetool`
and a portable Python 3.12 from python-build-standalone (URL/version can be overridden
with `PYTHON_URL`, `PYTHON_VERSION`, `PYTHON_RELEASE`). The output directory can be
changed with `OUTPUT_DIR=/path ./build_appimage.sh`.

Important notes:

- **Fully standalone build.** The AppImage bundles the Python 3.12.16 interpreter, the
  standard library, SQLite/SSL/ctypes and the pure-Python packages `pypdf` and `jeepney`
  (`app/vendor`). The system `python3`, pip packages, `poppler-utils`, GTK, PyGObject,
  `libayatana-appindicator3`, `zenity` and `notify-send` are **not required**. It also
  contains the application code (`kb.py`, `app/` with PDF.js static files, Umo Editor,
  styles, icons), `AppRun`, the `.desktop` file and the icon; the `data/` folder and the
  database are **not included** — the script explicitly verifies this.
- **System requirements:** Linux x86_64 (aarch64 is built separately) with glibc and a
  browser for the web interface. The tray icon needs a session D-Bus and a
  StatusNotifier host (Waybar/panel); without one the server runs without an icon.
  Mounting the AppImage via FUSE requires `fusermount`; without it, run with
  `--appimage-extract-and-run`.
- **The database is stored outside the application.** When the AppImage runs, the
  database is created in `~/.local/share/html-kb/` (`$XDG_DATA_HOME/html-kb`), which
  contains `kb.sqlite3`, `articles/` and `files/`. Sections, subsections, articles,
  notes, tags and tag assignments live in the SQLite database, not inside the AppImage.
  Settings live in `~/.config/html-kb/settings.json`, the icon cache in
  `~/.cache/html-kb/`. The `KB_DATA` variable, the `--data` flag or **Settings →
  Database storage** let you point to another database folder (for example, an existing
  project `data/` folder).
- **PDF text extraction** uses `pdfinfo`/`pdftotext` when they are present in the system,
  and otherwise the bundled `pypdf` fallback (no external programs required).
- **The tray in the AppImage** uses the bundled StatusNotifierItem on `jeepney` (no GTK
  or libappindicator). The **Settings…** and **Change port…** items open the settings
  page in the browser; toggling local network access works directly from the menu.
- Launch: `./dist/html-kb-x86_64.AppImage` (with no arguments it runs `serve` with the
  tray icon). Regular commands can be passed through: `... import file.html`,
  `... serve --port 9000`, `... serve --bg` (or simply `... --bg` to start in the
  background detached from the terminal), `... list`, `... export`, etc. The first
  launch creates an empty database; an existing database can be moved to
  `~/.local/share/html-kb/`, selected in **Settings → Database storage**, or imported
  from a ZIP archive through the web interface.
- The database storage location can be changed in **Settings → Database storage**: the
  current database is moved to the new folder (or an existing database is connected),
  and the path is remembered.
- If FUSE is not available on the system, run the AppImage as:
  `./dist/html-kb-x86_64.AppImage --appimage-extract-and-run`.

## How It Works

```text
html-kb/
├── kb                  # launcher
├── kb.py               # CLI
├── note-editor/        # note editor sources (Vue 3 + Umo Editor)
│   ├── src/            # NoteEditor.vue, main.js, note-editor.css
│   ├── scripts/        # copying Umo external assets
│   ├── package.json / package-lock.json
│   └── vite.config.js
├── app/
│   ├── extract.py      # HTML parsing: title, URL, description, text
│   ├── pdfextract.py   # PDF: pdfinfo + pdftotext (metadata, text, pages) / pypdf fallback
│   ├── imageextract.py # JPEG/PNG: signature, dimensions from headers
│   ├── importer.py     # HTML/PDF/JPEG/PNG import and SHA-256 deduplication
│   ├── archive.py      # ZIP archive export/import (manifest.json + files)
│   ├── stemming.py     # tokenization and Snowball stemming (ru/en)
│   ├── search.py       # FTS5 index, queries, highlighted snippets
│   ├── store.py        # SQLite: articles, sections, links, files
│   ├── settings.py     # user settings: port, network, theme, language, section colors
│   ├── i18n.py         # HTML/JS localization (ru/en), dynamic /i18n.js
│   ├── i18n_catalog.py # English string catalog and template rules
│   ├── sni.py          # standalone pure-Python StatusNotifierItem tray via jeepney
│   ├── desktop.py      # tray (SNI), port/network restart, dialogs and notifications
│   ├── web.py          # HTTP server and HTML interface (stdlib)
│   ├── static/         # style.css, app.js
│   │   ├── pdf_viewer.css / pdf_viewer.js         # PDF viewing
│   │   ├── image_viewer.css / image_viewer.js     # image viewing
│   │   ├── open_header.js                          # /open/<id>: attachments and header scrolling
│   │   ├── tray-icon.png                           # system tray application icon
│   │   ├── tray-icon-*.argb                        # SNI icon pixmaps
│   │   ├── app-icon.png                            # 256×256 icon for the AppImage
│   │   ├── pdfjs/      # PDF.js 3.11 + cmaps + standard_fonts (Apache-2.0)
│   │   └── umo/        # bundled Umo Editor: note-editor.js/.css + external/
│   └── vendor/
│       ├── snowball/   # Snowball stemmers (BSD-3-Clause, see COPYING)
│       ├── pypdf/      # pypdf — PDF text extraction without poppler (BSD-3-Clause)
│       └── jeepney/    # jeepney — pure-Python D-Bus for the tray (MIT)
├── build_appimage.sh   # builds dist/html-kb-<arch>.AppImage (code without data/)
├── dist/               # finished AppImage after building
├── data/               # created on first launch (in source mode; in AppImage — ~/.local/share/html-kb)
│   ├── kb.sqlite3      # metadata, text, links, FTS index
│   ├── articles/       # copies of source files: sha256.html/.pdf/.jpg/.png and note-*.html
│   └── files/          # attachments uploaded through the interface
└── README.md
```

The `articles` table has `format` (`html`/`pdf`/`image`/`note`), `page_count`,
`image_width`, `image_height`, `note_content` (Umo Editor HTML for notes). For a note, a
ready-to-view HTML document is stored in `articles/` for viewing/archiving, while
`note_content` holds the editable content for reopening in Umo Editor. The `categories`
table has `parent_id` for subsections (one nesting level; `ON DELETE CASCADE`). Old
databases migrate automatically on startup — the `categories` table is rebuilt while
preserving sections and material assignments.

On HTML import, text is extracted without `<script>`, `<style>`, `<noscript>`, `<svg>`
and similar tags. The title comes from `og:title` / `<title>` / the first `<h1>`; the
source URL from `rel="canonical"`, `og:url`, `<base href>` or a `saved from url`
comment. The encoding is detected automatically (UTF-8, meta charset, cp1251).

The note editor sources are in `note-editor/` (Vue 3 + Umo Editor). The built files
(`app/static/umo/note-editor.js`, `note-editor.css`, `external/`) are already compiled
and work without Node.js. They can be rebuilt after changes with
`cd note-editor && npm ci && npm run build` (requires Node.js/npm and internet access to
install dependencies).

### Search

- FTS5 table `articles_fts` with `title_stem`, `text_stem`, `tags_stem` fields.
- Queries and documents (HTML, PDF, note text, image titles and tags) are passed through
  the stemmer, so cases and endings do not interfere.
- Multiple words are searched with AND semantics; title and tag weights are higher than
  text weight.
- The section filter in search includes the section's subsections; results show the
  section as `Section / Subsection`.
- If FTS returns no results, a fallback substring search is used.
- Search is limited to 100 results sorted by relevance.

### Backup: ZIP Archive

Web interface: **⚙ Manage sections** → **Database backup** block.

- **Download ZIP** — starts a background export task
  (`POST /api/archive/export/start`), shows the stages and a progress bar, and
  automatically downloads the archive when finished
  (`/archive/export/<job_id>/download`). The direct `GET /archive/export` link remains as
  a JavaScript-free fallback.
- **Import ZIP…** — after confirmation uploads the archive (upload progress is shown from
  XHR data), then starts a background processing task; the panel shows stages and
  progress. On success the database is completely replaced and the page reloads with a
  message. On error the current database is left unchanged, and the failing stage is
  highlighted in red with the error text.

Stages and progress:

- export: **Preparing file list** → **Packing files into archive** (file i of N, X MB of
  Y MB processed) → **Finalizing archive** → **Done**;
- import: **Uploading archive** → **Validating archive** → **Extracting and verifying
  SHA-256** (file i of N, X MB of Y MB) → **Building database and search index** (i of N
  materials) → **Replacing current database** → **Done**.

The task status is polled via `GET /api/archive/jobs/<job_id>`; only one archive
operation can run at a time. Tasks and temporary files live in server memory and are
cleaned up automatically (a finished export remains available for download for one
hour).

Archive structure:

```text
kb-archive-….zip
├── manifest.json                  # all metadata as readable, indented UTF-8 JSON
├── articles/<stored_name>         # copies of HTML/PDF/JPG/PNG materials
└── files/<stored_name>            # uploaded attachments
```

What `manifest.json` contains:

- `format: "html-kb-archive"`, `version: 1`, `exported_at`, `counts`;
- `sections` — a tree of top-level sections with nested `subsections` (for readability:
  what is where);
- `categories` — a flat list of sections: `id`, `name`, `parent_id`, `position`;
- `articles` — materials: `id`, `title`, `original_name`, `stored_name`, `file_hash`,
  `format`, `page_count`, image dimensions, `source_url`, `site`, `description`,
  `saved_at`, `imported_at`, `file_size`, `category_id`, **`section`**,
  **`subsection`**, **`tags`**, `text`, `text_length`, `note_content` (Umo Editor HTML
  for notes);
- `attachments` — attachments: `id`, `article_id`, `original_name`, `stored_name`,
  `mime`, `size`, `uploaded_at`;
- `links` — links and materials: `id`, `article_id`, `kind`
  (`article`/`video`/`file`/`web`), `title`, `url`, `target_article_id`, `file_id`,
  `created_at`.

Import:

- verifies the archive format/version, paths (protection against path traversal), links
  between entities, file existence and the SHA-256 of every material file;
- builds the new database in a temporary folder (SQLite + `articles/` + `files/`,
  repopulating the FTS index) and replaces the `data/` directory only after the build
  succeeds; on any error the current database remains untouched;
- preserves section/material/link/attachment IDs, so links and attachments are restored
  as they were;
- **the imported configuration completely overwrites the existing one**: sections,
  subsections, materials, tags, links, attachments and files are replaced with the
  archive contents.

CLI:

```bash
./kb export ~/backups/kb-$(date +%F).zip
./kb import-zip ~/backups/kb-2026-12-23.zip --yes
```

Without `--yes`, `import-zip` asks for confirmation. You can also still copy the `data/`
folder as a whole (`cp -a data ~/backups/...`) — that is a full snapshot of the
database.

## Limitations and Security

- The application is designed for **local personal use** and has no authentication. Do
  not expose the port to the internet without a reverse proxy with authentication.
- Scripts in saved HTML pages are disabled. If a page does not display properly without
  JS (rare for SingleFile, which saves the already-built DOM), open the original file
  from the import folder in a browser.
- Links, tags and files are added **to the material in the database** (blocks on the
  article page); the original HTML or PDF is not edited. This keeps the archive
  immutable and relationships manageable.
- Full-text search covers HTML pages and the PDF text layer, but not the contents of
  attached files or image pixels; for JPG/PNG only the title and tags are searched.
- Importing a ZIP archive completely replaces the database; export the current state
  before importing if you need it. Only archives of format `html-kb-archive` version 1
  created by this application can be imported.
- **Notes and Umo Editor:** the Umo Editor itself uses English (`en-US`) because the
  package has no Russian locale; the shell around the editor (title, section, tags,
  buttons, statuses, the “Start writing a note…” placeholder) is translated together
  with the rest of the interface (Russian/English). Images/files inserted into a note
  are stored inside its HTML as data URLs (up to 15 MB per file), so a note with large
  attachments increases the size of the database and ZIP archive. A note can be opened
  in a new tab as ready HTML and edited with the **✎ Edit** button.
- SingleFile saves a page as a single self-contained `.html` file — those are imported
  losslessly. Older “Save as… complete” pages (HTML + `_files` folder) do not bring the
  resource folder along; it is better to re-save such pages with SingleFile.
- PDF text extraction uses `poppler-utils` when available; otherwise the bundled `pypdf`
  fallback is used. Viewing works without either.

## Licenses

The application code was written for this project. `app/vendor/` includes third-party
libraries `snowball` (BSD-3-Clause), `pypdf` (BSD-3-Clause) and `jeepney` (MIT) — their
license texts are located alongside them (`COPYING`/`LICENSE`). `app/vendor/snowball/`
contains files from the [snowballstemmer](https://snowballstem.org/) library under the
BSD-3-Clause license (text in `app/vendor/snowball/COPYING`). `app/static/pdfjs/`
includes [PDF.js](https://mozilla.github.io/pdf.js/) 3.11.174 under the Apache-2.0
license (text in `app/static/pdfjs/LICENSE`).

The note editor uses [Umo Editor](https://github.com/umodoc/editor) 11.1.1 under the MIT
license (text in `app/static/umo/LICENSE-UMO-EDITOR`); Umo Editor external resources
(`libs`, `icons`, `static`) are in `app/static/umo/external/` and include third-party
libraries (KaTeX, Mermaid, ECharts, Plyr, etc.) with their own licenses.
