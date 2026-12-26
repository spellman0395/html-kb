# Knowledge Base for HTML Pages, PDF Files, Images, and Notes

Knowledge Base is a local web application. Use it to collect and find saved HTML
pages, PDF files, JPEG and PNG images, and notes. The application runs on a local
HTTP server. It stores data in SQLite and does not need an internet connection.

The source version uses Python 3.10 or later and the Python standard library. It
does not need third-party Python packages.

Original files do not change. On import, the application copies each file to
`data/articles/`. It writes metadata and search text to SQLite. HTML pages, PDF
files, images, and notes open in one viewer on the material page.

## Features

- **Home page.** The top area shows top-level sections and the number of materials
  in each section. Select a section to show its materials and subsections.
  Subsections are filters inside the selected section. The `Manage sections`
  button opens the section management page.
- **Sections and subsections.** Each section can contain subsections. The nesting
  level is one. Use `/sections` to create, rename, and delete sections and
  subsections. On a card or material page, select a section or subsection from
  the grouped list `Section / Subsection`. The `New section...` item creates a
  top-level section. Different sections can contain subsections with the same
  name. When you delete a section, the application deletes its subsections and
  moves the materials to `Uncategorized`.
- **HTML, PDF, and image import.** Use a folder with the command line interface,
  or drag files to the web interface. Supported formats are `.html`, `.htm`,
  `.pdf`, `.jpg`, `.jpeg`, and `.png`. The importer uses SHA-256 to find
  duplicates. It skips duplicate files. On the `Add file` page, you can select a
  section or subsection and enter tags. The application applies the section and
  tags to all files in the upload. For an existing duplicate, the application
  updates the section and adds the tags.
- **Notes with Umo Editor.** The `New note` button on the home page opens the Umo
  Editor. The editor uses Vue 3 and Tiptap and is stored locally in
  `app/static/umo/`. A note has a title, section or subsection, and tags. The
  application saves the note as HTML. A note has a card in its section. Search,
  tags, links, attachments, ZIP export, and delete work for notes in the same way
  as for other materials. The `Edit` button on the note page opens the note in
  Umo Editor again. The note stores inserted images and files in its HTML as data
  URLs. The maximum size of one inserted file is 15 MB.
- **Full-text search.** The search index contains the title, tags, and all text of
  HTML pages and PDF files. Search handles Russian and English word forms. It
  matches Russian words in different grammatical cases and matches English
  singular and plural forms. Search results show highlighted text. You can filter
  results by section.
- **Tags for images.** A JPG or PNG file is a material. You can set its section,
  tags, and title. You can add links and attachments to it. Search finds images by
  title and tags. The application does not use OCR and does not read text from
  image pixels.
- **One viewer for all materials.** HTML pages, PDF files, images, and notes open
  in the same area on the material page. The toolbar has the `Open in new tab`
  button.
  - An HTML page keeps its layout and images. Scripts do not run.
  - A PDF file opens in the PDF.js viewer. The viewer has pages, zoom, and `Fit
    width` controls.
  - An image opens in the image viewer. The viewer has `Fit`, zoom `-` and `+`,
    `1:1`, and pixel dimensions.
  - A note opens in its HTML wrapper. The wrapper has the `Edit` button.
- **ZIP backup.** On the `Manage sections` page, the `Database backup` block has
  two buttons. `Download ZIP` exports all files and a `manifest.json` file with
  sections, subsections, tags, links, attachments, and material text. `Import
  ZIP...` uploads an archive and replaces the current database: sections,
  subsections, materials, tags, links, attachments, and files. The CLI has the
  commands `./kb export` and `./kb import-zip`.
- **Article download.** You can download each article, PDF file, image, or note
  as its source file from `/download/<id>`. The HTTP response has
  `Content-Disposition: attachment`. Use the download button on a material card,
  in search results, on the material page, or on the `/open/<id>` page.
- **Attached files.** Each material page has an `Attached files` block below the
  title. The block has the `Attach file` button and the list of attachments. You
  can upload multiple files at one time. Click an item in the list to download the
  file. Use the delete button to delete the attachment.
- **Links and materials.** You can add three link types to a material: links to
  other articles, documents, or images in the database; videos with YouTube or
  other HTTP(S) URLs; and external links.
- **New tab page.** The `Open in new tab` button on a card, in search results, or
  on a material page opens `/open/<id>`. The top toolbar has `Back to article`,
  `Home`, and `To section` buttons. The `To section` button opens the article
  section page. For a material without a section, it opens `Uncategorized`. The
  toolbar also shows the title and the attached files. Click an attached file to
  download it. The `Add file` button adds a new attachment. Below the toolbar is
  the saved HTML page, PDF file, image, or note. The toolbar is not fixed. When
  you scroll the content, the toolbar moves up with the start of the page.
- **Metadata.**
  - HTML: title, source URL, site, description, and save date.
  - PDF: title from the file metadata or from the first text line or file name,
    page count, description from `Subject` or the start of the text, save date,
    and size.
  - Image: title from the file name, format (JPG or PNG), width and height in
    pixels, file size, and save date.
  - Note: title, section or subsection, tags, Umo Editor HTML content, and the
    text extracted from the HTML for search.
  You can change the title, tags, and section in the interface.
- **View isolation.** The HTTP response for a saved HTML page uses a sandbox and
  CSP. Scripts in the page do not run. PDF.js draws PDF pages on a canvas and
  uses `isEvalSupported: false`. The server sends images only as `image/jpeg` or
  `image/png` with `X-Content-Type-Options: nosniff`. On save, the application
  removes `<script>`, `<iframe>`, event handler attributes, and `javascript:`
  links from note HTML. The application shows a note in a sandboxed area.
- **Settings page.** The `Settings` button is on the home page and in the top
  navigation. The `/settings` page has these controls:
  - **Interface language:** Russian or English. The first launch uses English
    until the settings file exists. The application saves the selected language
    in `settings.json` and uses it at the next launch. The language setting
    changes the application pages, the `/open/<id>` toolbar, the PDF and image
    viewers, the note editor shell, the tray menu, notifications, and dynamic
    messages and confirmations. The application applies the change immediately.
  - **Theme:** light or dark. The theme applies to the home page, search,
    material pages, settings, sections, PDF and image viewers, and the
    `/open/<id>` toolbar.
  - **Section button colors:** one color for each section, each subsection, and
    `Uncategorized`. The color applies to the section dot, the section button
    border and highlight on the home page, the active subsection, and the
    section heading. Select the default color again to remove the custom color.
  - **Server settings:** current local and network addresses, port, and local
    network access. When you start the application with `./kb serve`, the server
    applies a change immediately. It restarts, and the page opens at the new
    address. The tray menu shows the new values. If the server does not have a
    dynamic controller (for example, a direct `KBHTTPServer` instance), the
    application saves the settings and applies them after a restart.
  - **Database storage:** current folder with `kb.sqlite3`, `articles/`, and
    `files/`. If the new folder does not exist or is empty, the application moves
    the current database to the new folder. If the new folder contains
    `kb.sqlite3`, the application connects to that database. The application
    saves the path in `settings.json`. The `--data` option and the `KB_DATA`
    variable override this path.
  The application stores the theme, language, section colors, and database path
  in `~/.config/html-kb/settings.json`.
- **System tray icon.** When `./kb serve` starts, the application shows a blue
  `K` icon in the system tray (StatusNotifierItem). Click the icon to open the
  menu:
  - `Current: http://127.0.0.1:<port>/` shows the current local address. If local
    network access is on, `On network: http://<IP>:<port>/` lines show each
    network interface.
  - `Open in browser` opens the current address in the default browser.
  - `Change port (currently ...)...` asks for a new port (1 to 65535). The
    application checks that the port is free, restarts the server on the new
    port, and saves the setting.
  - `Local network access: enabled/disabled` changes the server bind address
    between `127.0.0.1` (this computer only) and `0.0.0.0` (local network
    access).
  - `Exit` stops the server and removes the icon.
  The application reads port, network mode, theme, language, and section colors
  from `~/.config/html-kb/settings.json`, or from
  `$XDG_CONFIG_HOME/html-kb/settings.json`, or from the path in the `KB_CONFIG`
  variable. The `./kb serve --port N --host H` options override the settings for
  one run. The `--no-tray` option disables the tray icon. The source version uses
  GTK 3 (`python3-gi`) and `libayatana-appindicator3` for the tray. If these
  libraries are not available, it uses a standalone StatusNotifierItem written
  in Python (`jeepney` in `app/vendor`) over the session D-Bus. In standalone
  mode, the port dialog opens the settings page in the browser. The application
  does not need `zenity`, `kdialog`, or `notify-send`. If there is no graphics
  session or D-Bus, the server runs in the terminal.
- **Dependencies.** The source version needs Python 3.10 or later and SQLite with
  FTS5. PDF text extraction uses `pdfinfo` and `pdftotext` from `poppler-utils`
  when these tools exist. If the tools do not exist, the application uses the
  included `pypdf` engine (`app/vendor/pypdf`). PDF.js, the Snowball stemmers
  (`app/vendor/snowball`), and the Umo Editor note editor are in `app/static/`.
  The AppImage includes the Python interpreter and all other components.

## Quick start

```bash
cd ~/html-kb

# 1. Import all HTML, PDF, and image files from a folder (recursive)
./kb import ~/Downloads/saved-pages

# 2. Start the application
./kb serve
```

Open <http://127.0.0.1:8765> in a browser. The system tray shows the `K` icon.
Use the tray menu to view the current address, open it in the browser, change the
port, or change local network access.

1. Click `Manage sections` on the home page. Create top-level sections and
   subsections on the management page.
2. Click a section in the top list. The page shows the materials in the section.
   Use the subsection filters to show one subsection.
3. Use the grouped list on a card or material page to select a section or
   subsection. Select `New section...` to create a top-level section.
4. Click `New note` on the home page. If a section is open, the note uses that
   section. Enter a title. Select a section and tags when necessary. Write the
   note text in Umo Editor. Click `Save`. To edit the note later, click `Edit`.
5. Click `Settings` on the home page or in the top navigation. Set the interface
   language, theme, section button colors, port, local network access, and
   database storage folder. The tray menu has the same server settings.
6. Click `Add file` in the top right corner. Select a section or subsection.
   Enter tags separated by commas when necessary. Drag the files to the upload
   area. You can also set the section and tags later on the material page or
   card.
7. Open a material. HTML pages, PDF files, images, and notes open in the same
   viewer. Use the `Attached files` block to add attachments. Use the `Links and
   materials` block to add related articles, videos, and external links.
8. For an image, set tags on the material page. For example: `schemas, servers,
   infrastructure`.
9. Use the search field at the top or the search field on the home page.
10. For a backup, open `Manage sections` and find the `Database backup` block.
    Click `Download ZIP`. To restore an archive, click `Import ZIP...` in the
    same block. ZIP import replaces the current database.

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

- `serve` starts the web interface and the tray icon. The default address and
  port come from `~/.config/html-kb/settings.json`. The initial value is
  `127.0.0.1:8765`. The `--host` and `--port` options override the address and
  port for one run. The `--no-tray` option disables the tray icon.
- `serve --bg` starts the server in the background and detaches it from the
  terminal. The command prints the address, PID, log path, and PID file path. It
  then exits, and the application continues to run when the terminal closes. The
  server creates a new session and ignores SIGHUP. The PID and log files are
  `~/.local/state/html-kb/serve.pid` and
  `~/.local/state/html-kb/serve.log` (`$XDG_STATE_HOME/html-kb`). To stop the
  server, use `kill $(cat ~/.local/state/html-kb/serve.pid)`. The short form
  `./kb --bg` and `./html-kb-*.AppImage --bg` have the same result as
  `serve --bg`.
- `import` imports `.html`, `.htm`, `.pdf`, `.jpg`, `.jpeg`, and `.png` files
  from one or more paths. It processes folders recursively. It skips a file when
  a file with the same SHA-256 exists in the database.
- `list` prints the materials to the console.
- `stats` prints the number of materials, PDF files, images, sections, and
  links, and the total size.
- `reindex` rebuilds the FTS index. Use it after a manual database change.
- `export [archive.zip]` exports the database to a ZIP archive. The default name
  is `kb-archive-YYYYMMDD-HHMMSS.zip` in the current folder.
- `import-zip archive.zip [--yes]` imports a ZIP archive and replaces the
  current database. Without `--yes`, the command asks for confirmation.

The default database folder is `./data` in the application folder. Use `--data`
or the `KB_DATA` variable to select a different folder.

PDF text extraction uses `poppler-utils` when these tools are available:

```bash
sudo apt install poppler-utils   # optional: pdfinfo, pdftotext
```

If `poppler-utils` is not available, the application uses the included `pypdf`
engine for PDF metadata and text.

## PDF and image viewing

### PDF

- A PDF file opens in the same viewer area as an HTML page. The viewer has the
  same outer toolbar, height, and `Open in new tab` button.
- The `/view/<id>` page uses PDF.js 3.11 from `app/static/pdfjs/` (Apache-2.0).
  PDF.js reads the source file from `/raw/<id>` and draws each page on a
  `<canvas>` element.
- The toolbar has these controls: previous page (`<`) and next page (`>`),
  `1 / N`, zoom out (`-`), current zoom (`100%`), zoom in (`+`), and `Fit width`.
  Pages are in one continuous column. The default zoom fits the window width.
- The `Open in new tab` button opens `/open/<id>`. That page has the attachment
  toolbar and the PDF.js viewer. The source PDF is also available at `/raw/<id>`
  with the `application/pdf` type and `Content-Disposition: inline` for the
  browser PDF viewer.
- On import, the application extracts text with `pdftotext -layout` into the
  full-text index. It gets the title and page count from `pdfinfo`. If poppler is
  not available, it uses the included `pypdf` engine for metadata, page count,
  and text.

### JPG and PNG images

- The importer identifies the format from the file signature: JPEG `FF D8 FF`
  and PNG `89 50 4E 47...`. A renamed file with a different extension imports in
  the correct format. The importer rejects a `.jpg` or `.png` file when the file
  is not a JPEG or PNG image.
- The importer reads width and height from the file headers (PNG IHDR or JPEG
  SOF). It does not use third-party libraries. The card, search results, and
  material page show these dimensions.
- The image viewer is `/view/<id>` (`image_viewer.js` and `image_viewer.css`). It
  shows the image in the center on the same light background as the PDF viewer.
  The toolbar has zoom out (`-`), current zoom, zoom in (`+`), `Fit`, and `1:1`
  (actual size). When the image is larger than the viewport, the viewer scrolls
  it. The viewer recalculates `Fit` when the window size changes. The viewer does
  not scale a small image above 100%.
- The `Open in new tab` button opens `/open/<id>`. That page has the attachment
  toolbar and the image viewer. The source image is also available at
  `/raw/<id>` with the `image/jpeg` or `image/png` type and `Content-Disposition:
  inline`.
- **Tags and search.** The search index does not contain image pixels. It
  contains the title and tags. Section filters, links, and attachments also work
  for images. Set tags in the `Tags` field on the image page, separated by
  commas. For example: `schemas, servers, infrastructure`.
- **EXIF data.** The importer does not read EXIF metadata. It gets the date from
  the file modification time. It does not extract the author, camera, or
  geolocation. It does not use OCR. You can add this information to the title or
  tags manually.

### PDF limits

- **Scanned pages.** The application does not use OCR. A PDF file with page
  images and no text layer opens and is searchable by title, tags, and
  description. Search does not find text inside the page images.
- **Password-protected PDF files.** The application imports a password-protected
  PDF file. Without the password, the application cannot extract text. The
  built-in viewer can fail to open the file. In this case, use the `Open in new
  tab` link and the browser PDF viewer.

## AppImage build

The `build_appimage.sh` script in the project root builds one executable AppImage
file:

```bash
cd ~/html-kb
./build_appimage.sh
# output: dist/html-kb-x86_64.AppImage (aarch64: dist/html-kb-aarch64.AppImage)
```

The build script needs `tar` and `curl` or `wget`. It does not need system Python.
On the first build, it downloads `appimagetool` and a portable Python 3.12 from
python-build-standalone into `~/.cache/html-kb-build/`. You can change the Python
URL and version with `PYTHON_URL`, `PYTHON_VERSION`, and `PYTHON_RELEASE`. Use
`OUTPUT_DIR=/path ./build_appimage.sh` to change the output folder.

- **AppImage contents.** The AppImage contains the Python 3.12.16 interpreter,
  the standard library, SQLite, SSL, ctypes, and the Python packages `pypdf` and
  `jeepney` (`app/vendor`). It also contains `kb.py`, the `app/` package with
  static files (PDF.js, Umo Editor, styles, and icons), `AppRun`, the `.desktop`
  file, and the icon. The AppImage does not need system Python, pip packages,
  `poppler-utils`, GTK, PyGObject, `libayatana-appindicator3`, `zenity`, or
  `notify-send`. The build script stops if the AppDir contains a `data/` folder
  or a database file (`*.sqlite*`).
- **System requirements.** The AppImage needs Linux x86_64 (build aarch64
  separately) with glibc and a browser for the web interface. The tray icon needs
  a session D-Bus and a StatusNotifier host (Waybar or a panel). Without a host,
  the server runs without an icon. FUSE mount needs `fusermount`. Without FUSE,
  start the AppImage with `--appimage-extract-and-run`.
- **Database location.** The AppImage does not contain the database. On the first
  launch, the application creates the database in `~/.local/share/html-kb/`
  (`$XDG_DATA_HOME/html-kb`). This folder contains `kb.sqlite3`, `articles/`, and
  `files/`. Sections, subsections, articles, notes, tags, and tag assignments are
  in the SQLite database. Settings are in `~/.config/html-kb/settings.json`. The
  icon cache is in `~/.cache/html-kb/`. To use a different database folder, set
  `KB_DATA`, use `--data`, or select the folder in `Settings` > `Database
  storage`.
- **PDF text extraction.** If the system has `pdfinfo` and `pdftotext`, the
  AppImage uses these tools. If the system does not have them, the AppImage uses
  the included `pypdf` engine.
- **Tray.** The AppImage uses the included `jeepney` StatusNotifierItem. It does
  not need GTK or libappindicator. The `Settings...` and `Change port...` items
  open the settings page in the browser. The local network access item changes
  the server binding from the tray menu.
- **Start.** `./dist/html-kb-x86_64.AppImage` starts `serve` with the tray icon.
  You can also start it with no arguments from a file manager. You can pass the
  regular commands: `... import file.html`, `... serve --port 9000`, `... serve
  --bg`, `... --bg`, `... list`, `... export`, and other commands. The first
  launch creates an empty database. To use an existing database, move it to
  `~/.local/share/html-kb/`, select it in `Settings` > `Database storage`, or
  import a ZIP archive through the web interface.
- **Database folder change.** Use `Settings` > `Database storage` to change the
  database folder. The application moves the current database to the new folder
  or connects to an existing database there. The application saves the path.
- **No FUSE.** Start the AppImage with
  `./dist/html-kb-x86_64.AppImage --appimage-extract-and-run`.

## How it works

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

The `articles` table has these fields: `format` (`html`, `pdf`, `image`, or
`note`), `page_count`, `image_width`, `image_height`, and `note_content` (Umo
Editor HTML for notes). For a note, `articles/` contains the ready HTML document
for viewing and archive export. `note_content` contains the editable content for
Umo Editor. The `categories` table has `parent_id` for subsections. The nesting
level is one. The foreign key uses `ON DELETE CASCADE`. On startup, the
application updates an old database schema. The update keeps sections and
material assignments.

On HTML import, the extractor removes `<script>`, `<style>`, `<noscript>`,
`<svg>`, and similar tags from the text. The title comes from `og:title`,
`<title>`, or the first `<h1>`. The source URL comes from `rel="canonical"`,
`og:url`, `<base href>`, or a `saved from url` comment. The importer detects the
encoding: UTF-8, meta charset, or cp1251.

The note editor sources are in `note-editor/` (Vue 3 + Umo Editor). The built
files (`app/static/umo/note-editor.js`, `note-editor.css`, and `external/`) are
in the repository and do not need Node.js. To rebuild them after a source
change, run `cd note-editor && npm ci && npm run build`. This command needs
Node.js, npm, and an internet connection for dependency download.

### Search

- The FTS5 table `articles_fts` has fields `title_stem`, `text_stem`, and
  `tags_stem`.
- The search code sends queries and documents (HTML, PDF, note text, image
  titles, and tags) through the stemmer.
- Multiple words use AND logic. The title and tag weight is higher than the text
  weight.
- The section filter includes the section subsections. Results show the section
  as `Section / Subsection`.
- If FTS returns no result, the application uses substring search.
- Search returns a maximum of 100 results. It sorts the results by relevance.

### ZIP backup

Web interface: `Manage sections` > `Database backup`.

- **Download ZIP** starts a background export task
  (`POST /api/archive/export/start`). The page shows the stages and progress bar.
  When the export is complete, the browser downloads the archive from
  `/archive/export/<job_id>/download`. The direct `GET /archive/export` link
  works without JavaScript.
- **Import ZIP...** asks for confirmation, uploads the archive, and shows upload
  progress from XHR data. It then starts a background task. The page shows the
  stages and progress. On success, the application replaces the database and
  reloads the page with a message. On error, the current database does not
  change. The page marks the failed stage in red and shows the error text.

Stages:

- Export: `Preparing file list` > `Packing files into archive` (file i of N, X MB
  of Y MB) > `Finalizing archive` > `Done`.
- Import: `Uploading archive` > `Validating archive` > `Extracting and verifying
  SHA-256` (file i of N, X MB of Y MB) > `Building database and search index` (i
  of N materials) > `Replacing current database` > `Done`.

The page gets task status from `GET /api/archive/jobs/<job_id>`. The server runs
one archive operation at a time. The server keeps task data in memory. A
finished export stays available for download for one hour.

Archive structure:

```text
kb-archive-....zip
|-- manifest.json                  # all metadata as UTF-8 JSON
|-- articles/<stored_name>         # copies of HTML/PDF/JPG/PNG materials
`-- files/<stored_name>            # uploaded attachments
```

`manifest.json` contains:

- `format: "html-kb-archive"`, `version: 1`, `exported_at`, and `counts`.
- `sections`: a tree of top-level sections with `subsections`.
- `categories`: a list of sections with `id`, `name`, `parent_id`, and
  `position`.
- `articles`: `id`, `title`, `original_name`, `stored_name`, `file_hash`,
  `format`, `page_count`, image dimensions, `source_url`, `site`, `description`,
  `saved_at`, `imported_at`, `file_size`, `category_id`, `section`, `subsection`,
  `tags`, `text`, `text_length`, and `note_content` (Umo Editor HTML for notes).
- `attachments`: `id`, `article_id`, `original_name`, `stored_name`, `mime`,
  `size`, and `uploaded_at`.
- `links`: `id`, `article_id`, `kind` (`article`, `video`, `file`, or `web`),
  `title`, `url`, `target_article_id`, `file_id`, and `created_at`.

Import checks:

- The importer checks the archive format and version.
- The importer checks paths for path traversal.
- The importer checks links between entities.
- The importer checks that each file exists and has the correct SHA-256.
- The importer builds the new database in a temporary folder: SQLite,
  `articles/`, `files/`, and a new FTS index. It replaces the `data/` folder only
  after the build succeeds. On an error, the current database does not change.
- The importer keeps section, material, link, and attachment IDs. Links and
  attachments point to the same entities after import.
- **ZIP import replaces the current configuration.** Sections, subsections,
  materials, tags, links, attachments, and files become the archive contents.

CLI:

```bash
./kb export ~/backups/kb-$(date +%F).zip
./kb import-zip ~/backups/kb-2026-12-23.zip --yes
```

Without `--yes`, `import-zip` asks for confirmation. You can also copy the
`data/` folder with `cp -a data ~/backups/...` for a full database snapshot.

## Limits

- The application has no user authentication. Use it on a local computer or on a
  trusted local network. If you connect it to the internet, put it behind a
  reverse proxy with authentication.
- Scripts in saved HTML pages do not run. If a page does not display correctly
  without JavaScript, open the source file in a browser. SingleFile saves a page
  as one HTML file. Pages saved with "Web page, complete" (HTML and a `_files`
  folder) do not include the resource folder on import. Save these pages again
  with SingleFile.
- Links, tags, and files are records in the database. They connect to a material
  on its page. The original HTML or PDF file does not change.
- Search covers HTML text, the PDF text layer, and image titles and tags. Search
  does not cover attachment contents or image pixels.
- ZIP import replaces the database. Export the database before ZIP import when
  you need the current state. The importer accepts only `html-kb-archive` version
  1 archives from this application.
- Umo Editor uses English (`en-US`) because the package has no Russian locale.
  The note editor shell (title, section, tags, buttons, statuses, and the `Start
  writing a note...` placeholder) follows the interface language: Russian or
  English. A note stores inserted images and files as data URLs. One file can
  have a maximum size of 15 MB. Large attachments increase the database and ZIP
  archive size. You can open a note in a new tab as HTML and edit it with the
  `Edit` button.
- PDF text extraction needs `poppler-utils` or the included `pypdf` engine. PDF
  viewing uses PDF.js and does not need poppler.

## Licenses

The application code was written for this project. `app/vendor/` contains the
third-party libraries `snowball` (BSD-3-Clause), `pypdf` (BSD-3-Clause), and
`jeepney` (MIT). Their license texts are in the same folders (`COPYING` or
`LICENSE`). `app/vendor/snowball/` contains files from the
[snowballstemmer](https://snowballstem.org/) library under the BSD-3-Clause
license (text in `app/vendor/snowball/COPYING`). `app/static/pdfjs/` contains
[PDF.js](https://mozilla.github.io/pdf.js/) 3.11.174 under the Apache-2.0 license
(text in `app/static/pdfjs/LICENSE`).

The note editor uses [Umo Editor](https://github.com/umodoc/editor) 11.1.1 under
the MIT license (text in `app/static/umo/LICENSE-UMO-EDITOR`). Umo Editor
external resources (`libs`, `icons`, and `static`) are in
`app/static/umo/external/`. They contain third-party libraries (KaTeX, Mermaid,
ECharts, Plyr, and others) with their own licenses.
