# html-kb

`html-kb` is the knowledge base I use for saved HTML pages, PDFs, screenshots,
photos, and notes. It runs a web server on this machine and opens in a browser.
By default, the database and original files stay local. The app needs no
account or cloud service and can run without an internet connection.

Running from source needs Python 3.10+, its standard library, and SQLite with
FTS5. The app copies imported files to `data/articles/` and stores their
metadata and searchable text in SQLite. HTML, PDFs, images, and notes open from
their material pages.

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

To get started, create sections, then add notes or files:

1. On the home page, open `Manage sections` and add top-level sections and
   subsections.
2. Select a section to filter the home page. Its subsections appear as filters.
3. Click `New note`, enter a title, choose a section and tags, write in Umo
   Editor, and save. You can edit a note later with the `Edit` button.
4. Click `Add file` to upload HTML, PDF, JPG, or PNG files. Choose a section
   (or subsection) and tags before the upload. You can change them later on a
   card or material page.
5. Open `Settings` from the home page or top bar to change the language, theme,
   section colors, server port, local network access, or database folder.

### Working with materials

- **Sections and subsections.** Sections have one level of nesting and are
  managed at `/sections`. Cards and material pages use a grouped
  `Section / Subsection` list. `New section...` creates a top-level section.
  Subsection names can repeat under different sections. Deleting a section
  also deletes its subsections and moves their materials to `Uncategorized`.
- **Importing files.** Import HTML, PDF, JPG, and PNG files from the command
  line or drag them into the web interface. On `Add file`, the selected section
  and tags apply to every file in the upload. If a file is already in the
  database, the app assigns it to the selected section and appends the tags.
- **Notes.** The editor is Umo Editor (Vue 3 + Tiptap), bundled in
  `app/static/umo/`. A note has a title, section/subsection, tags, and saved
  HTML. Images and files inserted in a note are stored in that HTML as data
  URLs, up to 15 MB per file.
- **Attachments, links, and downloads.** `Attached files` appears under each
  material title. It lists attachments and has an `Attach file` button and a
  delete button for each attachment. Click an attachment to download it.
  `Links and materials` holds links to articles, documents, and images in the
  database, videos (YouTube or any HTTP(S) URL), and external links.

  Download an article, PDF, image, or note from `/download/<id>`. The response
  uses `Content-Disposition: attachment`. Download buttons appear on cards,
  search results, material pages, and `/open/<id>`.
- **Opening in a new tab.** `Open in new tab` opens `/open/<id>`. Its top bar
  has `Back to article`, `Home`, and `To section` (the article's section page,
  or `Uncategorized` if it has no section), followed by the title and
  attachments with an `Add file` button. The saved page, PDF, image, or note
  appears below. I made the toolbar scroll with the page instead of staying
  fixed over the content.
- **Metadata.** For HTML, the app stores a title, source URL, site, description,
  and save date. For PDFs, it stores a title from the metadata, first text line,
  or file name; page count; description from `Subject` or the start of the
  text; save date; and size. For images, it stores the file name as the title,
  format (JPG/PNG), dimensions, size, and save date. A note stores its title,
  section/subsection, tags, Umo Editor HTML, and extracted search text. Titles,
  tags, and sections can be edited in the interface.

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

- `serve` starts the web interface and tray icon. It reads the address and port
  from `~/.config/html-kb/settings.json`; the defaults are `127.0.0.1` and
  `8765`. Use `--host` or `--port` to override them for one run. `--no-tray`
  starts the server without a tray icon.
- `serve --bg` detaches the server from the terminal and returns. It prints the
  address, PID, log path, and PID file path. The process starts its own session
  and ignores SIGHUP, so closing the terminal does not stop it. The PID and log
  are in `~/.local/state/html-kb/serve.pid` and
  `~/.local/state/html-kb/serve.log` (`$XDG_STATE_HOME/html-kb`). Stop it with
  `kill $(cat ~/.local/state/html-kb/serve.pid)`. `./kb --bg` and
  `./html-kb-*.AppImage --bg` are shorthand for `serve --bg`.
- `import` recursively reads `.html`, `.htm`, `.pdf`, `.jpg`, `.jpeg`, and
  `.png` files from one or more paths. It skips files whose SHA-256 is already
  in the database.
- `list` prints the materials; `stats` prints counts and total size; `reindex`
  rebuilds the FTS index, for example after manual database edits.
- `export [archive.zip]` writes a ZIP archive. Without a path, it writes
  `kb-archive-YYYYMMDD-HHMMSS.zip` in the current directory.
- `import-zip archive.zip [--yes]` replaces the current database with the
  archive. Without `--yes`, it asks for confirmation.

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

Open `Settings` from the home page or top navigation, or go to `/settings`.
Theme, language, section colors, and database path are stored in
`~/.config/html-kb/settings.json` (or
`$XDG_CONFIG_HOME/html-kb/settings.json`; `KB_CONFIG` overrides the path).

- **Language:** Russian or English. A new installation uses English until a
  settings file exists. The selected language is saved for later launches.
  Translated parts include the pages, `/open/<id>` toolbar, PDF and image
  viewers, note editor shell, tray menu, notifications, and dynamic messages
  and confirmations.
- **Theme:** light or dark, applied to the pages, viewers, and `/open/<id>`.
- **Section colors:** a color for each section, subsection, and
  `Uncategorized`. It colors the dot, the section button border/highlight on
  the home page, the active subsection, and the section heading. Picking the
  default color removes the override.
- **Server settings:** shows the local and network addresses, port, and local
  network access. When running `./kb serve`, a change restarts the server,
  opens the new address, and updates the tray menu. A bare `KBHTTPServer`
  without the dynamic controller saves changes for the next start.
- **Database storage:** shows the folder that contains `kb.sqlite3`,
  `articles/`, and `files/`. Choosing a new or empty folder moves the current
  database there. If the folder already contains `kb.sqlite3`, the app uses
  that database. The selected path is saved for later starts; `--data` and
  `KB_DATA` override it.

The tray icon (StatusNotifierItem) has this menu:

- `Current: http://127.0.0.1:<port>/`, plus `On network: http://<IP>:<port>/`
  for each network interface when local network access is on;
- `Open in browser`;
- `Change port (currently ...)...` — asks for a port from 1 to 65535, checks
  that it is free, restarts the server, and saves it;
- `Local network access: enabled/disabled` — switches the bind address between
  `127.0.0.1` (this computer) and `0.0.0.0` (local network);
- `Exit` — stops the server and removes the icon.

In a source checkout, the tray uses GTK 3 (`python3-gi`) and
`libayatana-appindicator3`. Without them, it uses a Python StatusNotifierItem
over session D-Bus (`app/sni.py`, with `jeepney` in `app/vendor`). In this
mode, the port item opens the settings page in the browser. `zenity`,
`kdialog`, and `notify-send` are optional. Without a graphics session or
D-Bus, the server can still run in the terminal.

## Viewing PDFs and images

PDFs and HTML pages use the same viewer and outer toolbar. The toolbar includes
`Open in new tab`. The `/view/<id>` page loads PDF.js 3.11 from
`app/static/pdfjs/` (Apache-2.0). PDF.js reads the original from `/raw/<id>` and
draws pages on `<canvas>`. The toolbar has previous/next page, `1 / N`, zoom
out (`-`), current zoom, zoom in (`+`), and `Fit width`. Pages scroll
continuously; the initial zoom fits the window width. `/raw/<id>` also serves
the source as `application/pdf` with `Content-Disposition: inline`, for the
browser's PDF viewer.

The importer checks JPG/PNG signatures (`FF D8 FF` for JPEG, `89 50 4E 47` for
PNG), not just file extensions. A renamed image can still import; a non-image
named `.jpg` or `.png` is rejected. The app reads width and height from PNG
IHDR or JPEG SOF headers without a third-party library. Dimensions appear on
the card, in search results, and on the material page.

The image viewer at `/view/<id>` (`image_viewer.js` +
`image_viewer.css`) centers the image on the PDF viewer's light background.
Its toolbar has `-`, current zoom, `+`, `Fit`, and `1:1`. Zoomed images scroll;
resizing recalculates `Fit`, and small images are not enlarged above 100%.
`/raw/<id>` serves the source with `image/jpeg` or
`image/png` and `Content-Disposition: inline`.

Image text is not indexed. Search covers image titles and tags, and section
filters, links, and attachments work normally. Tags are set in the `Tags` field
on the image page, separated by commas (for example `schemas, servers,
infrastructure`).

## How the AppImage build works

Build the AppImage with `build_appimage.sh`:

```bash
cd ~/html-kb
./build_appimage.sh
# result: dist/html-kb-x86_64.AppImage (or dist/html-kb-aarch64.AppImage)
```

The build needs `tar` and either `curl` or `wget`, but not system Python. On the
first run, it downloads `appimagetool` and portable Python 3.12 from
python-build-standalone into `~/.cache/html-kb-build/`. Set `PYTHON_URL`,
`PYTHON_VERSION`, or `PYTHON_RELEASE` to change the Python download. Set
`OUTPUT_DIR=/path` to choose another output folder.

The AppImage contains the Python 3.12.16 interpreter, standard library, SQLite,
SSL, ctypes, `pypdf`, and `jeepney`, plus `kb.py`, `app/` (including PDF.js,
Umo Editor, CSS, JS, and icons), `AppRun`, the `.desktop` file, and the icon.
It does not include `data/` or a database; the build script stops if it finds
one in the AppDir. System Python, pip packages, `poppler-utils`, GTK,
PyGObject, `libayatana-appindicator3`, `zenity`, and `notify-send` are not
needed on the target machine.

Run the x86_64 image on Linux with glibc and a browser; build aarch64
separately. The tray needs session D-Bus and a StatusNotifier host such as
Waybar or a panel. Without a host, the server runs without an icon. AppImage
mounting needs `fusermount`; without FUSE, use `--appimage-extract-and-run`.

The database is kept outside the image. On first launch it is created in
`~/.local/share/html-kb/` (`$XDG_DATA_HOME/html-kb`) with `kb.sqlite3`,
`articles/`, and `files/`. Sections, subsections, articles, notes, tags, and
tag assignments live in SQLite. Settings are in
`~/.config/html-kb/settings.json`, and the icon cache is in
`~/.cache/html-kb/`. To use another folder, set `KB_DATA`, pass `--data`, or
choose it in `Settings` > `Database storage`.

Run `./dist/html-kb-x86_64.AppImage` with no arguments to start `serve` with the
tray icon. Subcommands are available too: `... import file.html`,
`... serve --port 9000`, `... serve --bg`, `... --bg`, `... list`, and
`... export`. The first launch creates an empty database. Move an existing
database to `~/.local/share/html-kb/`, select it in `Settings` >
`Database storage`, or import it through the web interface as a ZIP archive.
The AppImage tray uses the bundled `jeepney` item. `Settings...` and
`Change port...` open the settings page in the browser; the local network item
works from the menu.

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

The `articles` table stores `format` (`html`, `pdf`, `image`, or `note`),
`page_count`, `image_width`, `image_height`, and `note_content`. For notes,
`articles/` holds the HTML document used for viewing and archiving;
`note_content` holds the editable Umo Editor content. `categories.parent_id`
stores the one level of subsections and uses `ON DELETE CASCADE`. On startup,
the app migrates older database schemas and keeps section and material
assignments.

During HTML import, the app removes `<script>`, `<style>`, `<noscript>`,
`<svg>`, and similar tags from the text used for search. It takes the title
from `og:title`, `<title>`, or the first `<h1>`. It takes the source URL from
`rel="canonical"`, `og:url`, `<base href>`, or a `saved from url` comment.
Supported encoding detection includes UTF-8, meta charset, and cp1251.

The note editor sources are in `note-editor/`; the built files in
`app/static/umo/` are already in the repository and do not need Node.js. After
editing the editor source, rebuild with
`cd note-editor && npm ci && npm run build` (needs Node.js, npm, and internet
access for dependencies).

### Search

Search uses the FTS5 table `articles_fts`, which stores `title_stem`,
`text_stem`, and `tags_stem`. The stemmer processes queries and HTML, PDF, note,
and image-title text, as well as tags. Multiple words use AND. Title and tag
matches rank above text matches. Section filters include subsections, and
results show `Section / Subsection`. If FTS finds no match, the app tries a
substring search. It returns up to 100 results, sorted by relevance.

### ZIP backup

On the `Manage sections` page, open `Database backup` to use `Download ZIP` or
`Import ZIP...`.

- `Download ZIP` starts a background export with
  `POST /api/archive/export/start`. The page shows the stages and a progress
  bar, then downloads the archive from `/archive/export/<job_id>/download`.
  The direct `GET /archive/export` link also works without JavaScript.
- `Import ZIP...` asks for confirmation, uploads the archive, and reports
  upload progress from XHR data before starting the background import. On
  success, it replaces the database and reloads the page with a message. On
  failure, the current database stays in place and the failed stage shows the
  error in red.

Stages: export runs `Preparing file list`, `Packing files into archive` (file i
of N, X MB of Y MB), `Finalizing archive`, `Done`. Import runs `Uploading
archive`, `Validating archive`, `Extracting and verifying SHA-256` (file i of
N, X MB of Y MB), `Building database and search index` (i of N materials),
`Replacing current database`, `Done`.

`GET /api/archive/jobs/<job_id>` returns the job status. The server runs one
archive operation at a time. It keeps job data in memory and keeps a finished
export available for one hour.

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

Import checks the archive format and version, paths (including path traversal),
links between entities, file existence, and each material file's SHA-256. It
builds a database, `articles/`, `files/`, and a rebuilt FTS index in a
temporary folder.
Only after that succeeds does it replace `data/`; a failed import leaves the
current database in place. It keeps section, material, link, and attachment
IDs, so links and attachments still refer to the same records. The archive
replaces the database's sections, subsections, materials, tags, links,
attachments, and files.

CLI examples:

```bash
./kb export ~/backups/kb-$(date +%F).zip
./kb import-zip ~/backups/kb-2026-12-23.zip --yes
```

Without `--yes`, `import-zip` asks for confirmation. You can also make a full
snapshot by copying `data/` with `cp -a data ~/backups/...`.

## Known limitations

- There is no authentication. Do not expose the port directly to the internet.
  Use a local or trusted network, or put a reverse proxy with authentication in
  front.
- Scripts in saved HTML pages do not run. Pages that need JavaScript may not
  display; open the original file in a browser. SingleFile pages import as one
  HTML file. The older "Web page, complete" format stores assets in a `_files`
  folder, which is not imported. Save those pages with SingleFile instead.
- Links, tags, and files are database records attached to a material; they do
  not change the original HTML or PDF.
- Search covers HTML text, the PDF text layer, and image titles and tags. It
  does not search attachments or image pixels.
- There is no OCR for images or scanned PDFs. A PDF without a text layer opens
  and can be found by title, tags, and description, but not by its text.
- The app does not read image EXIF data. It uses the file modification time and
  does not extract author, camera, or location.
- Password-protected PDFs import, but the app cannot extract their text without
  a password, and its built-in viewer may not open them. Try `Open in new tab`
  or the browser's PDF viewer.
- Umo Editor itself uses English (`en-US`) because the package has no Russian
  locale. The note editor shell (title, section, tags, buttons, statuses, and
  the "Start writing a note..." placeholder) follows the chosen interface
  language. A note stores inserted images/files as data URLs, each limited to
  15 MB, so large attachments increase the size of the database and ZIP
  archive. A note can be opened as HTML in a new tab and edited with `Edit`.
- ZIP import replaces the whole database. Export first if you need to keep its
  current contents. The app accepts only its own `html-kb-archive` version 1
  files.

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
