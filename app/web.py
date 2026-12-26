"""Веб-интерфейс базы знаний (стандартная библиотека, без зависимостей)."""
from __future__ import annotations

import colorsys
import html
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
import uuid
import zlib
from collections import defaultdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse, urlsplit

from . import archive, i18n, settings as user_settings, store
from .extract import decode_html
from .importer import import_bytes
from .search import make_snippet, search_articles

MAX_IMPORT_UPLOAD = 256 * 1024 * 1024
MAX_FILE_UPLOAD = 300 * 1024 * 1024
MAX_ARCHIVE_UPLOAD = 2 * 1024 * 1024 * 1024
MAX_FORM = 2 * 1024 * 1024
MAX_JSON = 1 * 1024 * 1024
MAX_NOTE_JSON = 32 * 1024 * 1024

JOB_TTL_SECONDS = 3600
MAX_JOBS = 50

STATIC_DIR = Path(__file__).resolve().parent / "static"


class PayloadTooLarge(Exception):
    pass


def esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def qget(query: dict[str, list[str]], key: str, default: str = "") -> str:
    values = query.get(key)
    return values[0] if values else default


def fmt_date(value: str | None) -> str:
    if not value:
        return ""
    day = str(value)[:10]
    parts = day.split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[2]}.{parts[1]}.{parts[0]}"
    return day


def human_size(size: object) -> str:
    try:
        n = float(size or 0)
    except (TypeError, ValueError):
        return "0 Б"
    if n < 1024:
        return f"{int(n)} Б"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f}".replace(".", ",") + " КБ"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.1f}".replace(".", ",") + " МБ"
    return f"{n / (1024 * 1024 * 1024):.1f}".replace(".", ",") + " ГБ"


def host_of(url: str | None) -> str:
    if not url:
        return ""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def hue_for(name: str) -> int:
    return zlib.crc32(name.encode("utf-8")) % 360


def tags_chips(tags: str | None) -> str:
    parts = [t.strip() for t in (tags or "").split(",") if t.strip()]
    return "".join(f'<span class="tag">{esc(t)}</span>' for t in parts)


def category_display_name(name: str | None, parent_name: str | None = None) -> str:
    if not name:
        return "Без раздела"
    return f"{parent_name} / {name}" if parent_name else name


def _category_select_options(
    categories: list,
    selected_id: int | None = None,
    *,
    include_new: bool = True,
    include_uncategorized: bool = True,
) -> str:
    """<option>/<optgroup> для выбора раздела или подраздела."""
    tops = [c for c in categories if c["parent_id"] is None]
    children: dict[int, list] = defaultdict(list)
    for category in categories:
        if category["parent_id"] is not None:
            children[int(category["parent_id"])].append(category)

    options: list[str] = []
    if include_uncategorized:
        selected = " selected" if selected_id is None else ""
        options.append(f'<option value=""{selected}>Без раздела</option>')

    for top in tops:
        top_id = int(top["id"])
        kids = children.get(top_id, [])
        if kids:
            options.append(f'<optgroup label="{esc(top["name"])}">')
            selected = " selected" if selected_id == top_id else ""
            options.append(
                f'<option value="{top_id}"{selected}>{esc(top["name"])}</option>'
            )
            for child in kids:
                child_id = int(child["id"])
                selected = " selected" if selected_id == child_id else ""
                options.append(
                    f'<option value="{child_id}"{selected}>'
                    f'{esc(top["name"])} / {esc(child["name"])}</option>'
                )
            options.append("</optgroup>")
        else:
            selected = " selected" if selected_id == top_id else ""
            options.append(
                f'<option value="{top_id}"{selected}>{esc(top["name"])}</option>'
            )

    if include_new:
        options.append('<option value="__new__">＋ Новый раздел…</option>')
    return "".join(options)


def render_page(
    title: str,
    content: str,
    *,
    active: str = "",
    query: str = "",
    msg: str | None = None,
    err: str | None = None,
    wide: bool = False,
) -> str:
    flash = ""
    if msg:
        flash += f'<div class="flash flash-ok" role="status">{esc(msg)}</div>'
    if err:
        flash += f'<div class="flash flash-err" role="alert">{esc(err)}</div>'
    home_cls = " active" if active == "home" else ""
    settings_cls = " active" if active == "settings" else ""
    theme = user_settings.load_settings()["theme"]
    main_class = "container container-wide" if wide else "container"
    return f"""<!doctype html>
<html lang="ru" data-theme="{esc(theme)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — База знаний</title>
<link rel="stylesheet" href="/static/style.css">
</head>
<body>
<header class="topbar">
  <a class="brand" href="/" aria-label="На главную">
    <span class="brand-mark">К</span>
    <span class="brand-name">База знаний</span>
  </a>
  <form class="topsearch" action="/search" method="get" role="search">
    <input type="search" name="q" value="{esc(query)}" placeholder="Поиск по сохранённым статьям…" aria-label="Поиск по статьям">
    <button class="btn btn-sm" type="submit">Найти</button>
  </form>
  <nav class="topnav" aria-label="Навигация">
    <a class="navlink{home_cls}" href="/">Главная</a>
    <a class="navlink{settings_cls}" href="/settings">⚙ Настройки</a>
    <a class="btn btn-primary btn-sm" href="/add">+ Добавить файл</a>
  </nav>
</header>
<main class="{main_class}">
{flash}
{content}
</main>
<script src="/static/app.js" defer></script>
</body>
</html>
"""


def desktop_loopback_hosts() -> set[str]:
    return {"127.0.0.1", "localhost", "::1"}


def default_section_color(hue: int) -> str:
    r, g, b = colorsys.hls_to_rgb((hue % 360) / 360.0, 0.5, 0.62)
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, round(r * 255))),
        max(0, min(255, round(g * 255))),
        max(0, min(255, round(b * 255))),
    )


def section_style(
    category_id: int | None,
    name: str,
    colors: dict[str, str] | None = None,
    *,
    hue: int | None = None,
) -> str:
    if hue is None:
        hue = 215 if category_id is None and name == "Без раздела" else hue_for(name)
    key = "none" if category_id is None else str(category_id)
    style = f"--hue:{hue}"
    color = (colors or {}).get(key)
    if color:
        style += f";--section-color:{color}"
    return style


def _empty_state() -> str:
    return """
<div class="empty-state">
  <div class="empty-icon">📚</div>
  <h2>Пока нет статей</h2>
  <p>Добавьте HTML-файлы, сохранённые через SingleFile, PDF-документы или изображения JPG/PNG — вручную или импортируйте целую папку командой:</p>
  <pre><code>./kb import ~/Downloads/saved-pages</code></pre>
  <p><a class="btn btn-primary" href="/add">+ Добавить файл</a></p>
</div>
"""


def image_kind_label(stored_name: object) -> str:
    return "PNG" if str(stored_name or "").lower().endswith(".png") else "JPG"


ICON_TRASH = (
    '<svg class="icon-trash" viewBox="0 0 24 24" width="18" height="18" '
    'fill="none" stroke="currentColor" stroke-width="1.9" '
    'stroke-linecap="round" stroke-linejoin="round" '
    'aria-hidden="true" focusable="false">'
    '<path d="M3.5 6.5h17"/>'
    '<path d="M9 6.5V4.2c0-.7.5-1.2 1.2-1.2h3.6c.7 0 1.2.5 1.2 1.2v2.3"/>'
    '<path d="M18.5 6.5l-.9 12.6c-.1 1.2-1 1.9-2.2 1.9H8.6c-1.2 0-2.1-.7-2.2-1.9L5.5 6.5"/>'
    '<path d="M10 10.5v6.5"/>'
    '<path d="M14 10.5v6.5"/>'
    '</svg>'
)


def _article_card(article, categories) -> str:
    if article["format"] == "pdf":
        parts = ['<span class="badge badge-pdf">PDF</span>']
        if article["page_count"]:
            parts.append(f'<span>{int(article["page_count"])} стр.</span>')
        parts.append(f'<span class="sep">·</span><span>{esc(fmt_date(article["saved_at"]))}</span>')
        meta = "".join(parts)
    elif article["format"] == "image":
        label = image_kind_label(article["stored_name"])
        parts = [f'<span class="badge badge-image">{label}</span>']
        if article["image_width"] and article["image_height"]:
            parts.append(
                f'<span>{int(article["image_width"])} × {int(article["image_height"])}</span>'
            )
        parts.append(f'<span class="sep">·</span><span>{esc(fmt_date(article["saved_at"]))}</span>')
        meta = "".join(parts)
    elif article["format"] == "note":
        meta = (
            '<span class="badge badge-note">Заметка</span>'
            f'<span class="sep">·</span><span>{esc(fmt_date(article["saved_at"]))}</span>'
        )
    else:
        site = article["site"] or host_of(article["source_url"]) or "локальный файл"
        meta = (
            f'<span class="card-site" title="{esc(article["source_url"] or "")}">{esc(site)}</span>'
            f'<span class="sep">·</span><span>{esc(fmt_date(article["saved_at"]))}</span>'
        )
    desc = (
        f'<p class="card-desc">{esc(article["description"])}</p>'
        if article["description"] else ""
    )
    chips = tags_chips(article["tags"])
    tags_html = f'<div class="card-tags">{chips}</div>' if chips else ""

    quick = (
        f'<select class="quick-cat js-quick-cat" data-id="{article["id"]}" '
        f'title="Раздел статьи — выберите или создайте новый" aria-label="Раздел статьи">'
        f'{_category_select_options(categories, article["category_id"])}</select>'
    )

    title_plain = article["title"]
    delete_html = (
        f'<button type="button" class="card-delete js-article-delete" '
        f'data-id="{article["id"]}" data-title="{esc(title_plain)}" '
        f'title="Удалить из базы знаний" '
        f'aria-label="Удалить «{esc(title_plain)}» из базы знаний">{ICON_TRASH}</button>'
    )

    open_html = (
        f'<a class="card-open" href="/open/{article["id"]}" target="_blank" '
        f'rel="noopener noreferrer" title="Открыть в новой вкладке" '
        f'aria-label="Открыть «{esc(article["title"])}» в новой вкладке">Открыть ↗</a>'
    )
    download_html = (
        f'<a class="card-download" href="/download/{article["id"]}" download '
        f'title="Скачать статью" '
        f'aria-label="Скачать «{esc(article["title"])}»">⬇</a>'
    )

    edit_btn = (
        f'<button type="button" class="icon-btn card-edit js-title-edit" '
        f'data-id="{article["id"]}" data-title="{esc(title_plain)}" '
        f'title="Редактировать заголовок" '
        f'aria-label="Редактировать заголовок «{esc(title_plain)}»">✎</button>'
    )

    return f"""
<article class="card">
  <div class="card-title-row">
    <a class="card-title" href="/article/{article["id"]}">{esc(article["title"])}</a>
    {edit_btn}
  </div>
  <div class="card-meta">{meta}</div>
  {desc}
  {tags_html}
  <div class="card-foot">
    {quick}
    {delete_html}
    {download_html}
    {open_html}
  </div>
</article>"""


def _group_section(
    category,
    articles,
    all_categories,
    *,
    total_count: int | None = None,
    after_head: str = "",
    section_colors: dict[str, str] | None = None,
) -> str:
    if category is None:
        name = "Без раздела"
        hue = 215
        category_id = None
        count = len(articles)
        actions = ""
    else:
        name = category["name"]
        hue = hue_for(name)
        category_id = int(category["id"])
        count = total_count if total_count is not None else len(articles)
        actions = (
            f'<button type="button" class="icon-btn js-cat-rename" '
            f'data-id="{category["id"]}" data-name="{esc(name)}" '
            f'title="Переименовать раздел" aria-label="Переименовать раздел">✎</button>'
            f'<button type="button" class="icon-btn danger js-cat-delete" '
            f'data-id="{category["id"]}" data-name="{esc(name)}" '
            f'title="Удалить раздел" aria-label="Удалить раздел">{ICON_TRASH}</button>'
        )
    if articles:
        cards = "\n".join(_article_card(a, all_categories) for a in articles)
        body = f'<div class="cards-grid">{cards}</div>'
    else:
        body = (
            '<div class="group-empty">В этом разделе пока нет статей. '
            'Назначьте его статьям в карточках других разделов или внутри статьи.</div>'
        )
    group_style = section_style(category_id, name, section_colors, hue=hue)
    return f"""
<section class="group" style="{group_style}">
  <div class="group-head">
    <h2 class="group-title"><span class="dot"></span>{esc(name)}<span class="count">{count}</span></h2>
    <div class="group-actions">{actions}</div>
  </div>
  {after_head}
  {body}
</section>"""


def _search_result_card(row, stems: list[str]) -> str:
    site = row["site"] or host_of(row["source_url"]) or "локальный файл"
    if row["category_name"]:
        cat_label = category_display_name(
            row["category_name"], row["parent_category_name"]
        )
        badge = (
            f'<span class="badge" style="--hue:{hue_for(cat_label)}">'
            f'{esc(cat_label)}</span>'
        )
    else:
        badge = '<span class="badge badge-muted">Без раздела</span>'
    if row["format"] == "pdf":
        kind_meta = '<span class="badge badge-pdf">PDF</span>'
        if row["page_count"]:
            kind_meta += f'<span>{int(row["page_count"])} стр.</span>'
    elif row["format"] == "image":
        kind_meta = (
            f'<span class="badge badge-image">{image_kind_label(row["stored_name"])}</span>'
        )
        if row["image_width"] and row["image_height"]:
            kind_meta += (
                f'<span>{int(row["image_width"])} × {int(row["image_height"])}</span>'
            )
    elif row["format"] == "note":
        kind_meta = '<span class="badge badge-note">Заметка</span>'
    else:
        kind_meta = f"<span>{esc(site)}</span>"
    snippet = make_snippet(row["text"], stems)
    if not snippet and row["description"]:
        snippet = esc(row["description"])
    snippet_html = f'<p class="snippet">{snippet}</p>' if snippet else ""
    chips = tags_chips(row["tags"])
    tags_html = f'<div class="card-tags">{chips}</div>' if chips else ""
    open_html = (
        f'<a class="card-open result-open" href="/open/{row["id"]}" target="_blank" '
        f'rel="noopener noreferrer" title="Открыть в новой вкладке" '
        f'aria-label="Открыть «{esc(row["title"])}» в новой вкладке">Открыть ↗</a>'
    )
    download_html = (
        f'<a class="card-download result-download" href="/download/{row["id"]}" download '
        f'title="Скачать статью" '
        f'aria-label="Скачать «{esc(row["title"])}»">⬇</a>'
    )
    edit_html = (
        f'<button type="button" class="icon-btn card-edit result-edit js-title-edit" '
        f'data-id="{row["id"]}" data-title="{esc(row["title"])}" '
        f'title="Редактировать заголовок" '
        f'aria-label="Редактировать заголовок «{esc(row["title"])}»">✎</button>'
    )
    delete_html = (
        f'<button type="button" class="card-delete result-delete js-article-delete" '
        f'data-id="{row["id"]}" data-title="{esc(row["title"])}" '
        f'title="Удалить из базы знаний" '
        f'aria-label="Удалить «{esc(row["title"])}» из базы знаний">{ICON_TRASH}</button>'
    )
    return f"""
<article class="result">
  <div class="result-head">
    <a class="result-title" href="/article/{row["id"]}">{esc(row["title"])}</a>
    <div class="result-actions">
      {edit_html}
      {delete_html}
      {download_html}
      {open_html}
    </div>
  </div>
  <div class="result-meta">
    {badge}
    {kind_meta}
    <span class="sep">·</span><span>{esc(fmt_date(row["saved_at"]))}</span>
  </div>
  {snippet_html}
  {tags_html}
</article>"""


def _not_found_page() -> str:
    return render_page(
        "Страница не найдена",
        """
<div class="empty-state">
  <div class="empty-icon">🔍</div>
  <h2>Страница не найдена</h2>
  <p>Возможно, статья была удалена или ссылка устарела.</p>
  <p><a class="btn btn-primary" href="/">На главную</a></p>
</div>
""",
    )


def inject_base_target(html_text: str) -> str:
    tag = '<base target="_blank">'
    m = re.search(r"<head\b[^>]*>", html_text, re.IGNORECASE)
    if m:
        return html_text[: m.end()] + tag + html_text[m.end():]
    m = re.search(r"<html\b[^>]*>", html_text, re.IGNORECASE)
    if m:
        return html_text[: m.end()] + "<head>" + tag + "</head>" + html_text[m.end():]
    return tag + html_text


def render_pdf_viewer(article_id: int, title: str, pages: int) -> str:
    """HTML-страница встроенного просмотрщика PDF (PDF.js, локальные файлы)."""
    return f"""<!doctype html>
<html lang="ru" data-theme="{esc(user_settings.current_theme())}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<link rel="stylesheet" href="/static/pdf_viewer.css">
</head>
<body class="pdf-body">
<div class="pdf-app" id="pdf-app" data-pdf-url="/raw/{article_id}" data-fallback-url="/raw/{article_id}">
  <div class="pdf-toolbar" role="toolbar" aria-label="Управление просмотром PDF">
    <div class="pdf-toolbar-group">
      <button type="button" class="pdf-btn" id="pdf-prev" title="Предыдущая страница" aria-label="Предыдущая страница">‹</button>
      <span class="pdf-pageinfo"><input id="pdf-page-input" type="text" inputmode="numeric" value="1" aria-label="Номер страницы"> / <span id="pdf-page-total">{int(pages or 0)}</span></span>
      <button type="button" class="pdf-btn" id="pdf-next" title="Следующая страница" aria-label="Следующая страница">›</button>
    </div>
    <div class="pdf-toolbar-group">
      <button type="button" class="pdf-btn" id="pdf-zoom-out" title="Уменьшить" aria-label="Уменьшить">−</button>
      <span class="pdf-zoom-label" id="pdf-zoom-label">100%</span>
      <button type="button" class="pdf-btn" id="pdf-zoom-in" title="Увеличить" aria-label="Увеличить">+</button>
      <button type="button" class="pdf-btn pdf-fit" id="pdf-fit-width" title="Вписать по ширине">По ширине</button>
    </div>
  </div>
  <div id="pdf-status" class="pdf-status">Загрузка PDF… <a href="/open/{article_id}" target="_blank" rel="noopener noreferrer">Открыть в новой вкладке</a></div>
  <div id="pdf-pages" class="pdf-pages"></div>
</div>
<script src="/static/pdfjs/pdf.min.js"></script>
<script src="/static/pdf_viewer.js"></script>
</body>
</html>"""


def render_image_viewer(
    article_id: int,
    title: str,
    width: int,
    height: int,
    stored_name: str,
) -> str:
    """HTML-страница встроенного просмотрщика изображений JPEG/PNG."""
    label = image_kind_label(stored_name)
    dims = f"{int(width)} × {int(height)}" if width and height else ""
    meta_html = f"<span>{esc(label)}</span>" + (f"<span>{dims}</span>" if dims else "")
    return f"""<!doctype html>
<html lang="ru" data-theme="{esc(user_settings.current_theme())}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<link rel="stylesheet" href="/static/image_viewer.css">
</head>
<body class="image-body">
<div class="image-app" id="image-app" data-image-url="/raw/{article_id}" data-fallback-url="/raw/{article_id}">
  <div class="image-toolbar" role="toolbar" aria-label="Управление просмотром изображения">
    <div class="image-toolbar-group">
      <button type="button" class="image-btn" id="img-zoom-out" title="Уменьшить" aria-label="Уменьшить">−</button>
      <span class="image-zoom-label" id="img-zoom-label">100%</span>
      <button type="button" class="image-btn" id="img-zoom-in" title="Увеличить" aria-label="Увеличить">+</button>
      <button type="button" class="image-btn image-fit" id="img-fit" title="Вписать в окно">По размеру</button>
      <button type="button" class="image-btn image-fit" id="img-actual" title="Показать в натуральную величину">1:1</button>
    </div>
    <div class="image-meta">{meta_html}</div>
  </div>
  <div id="image-status" class="image-status">Загрузка изображения… <a href="/open/{article_id}" target="_blank" rel="noopener noreferrer">Открыть в новой вкладке</a></div>
  <div id="image-canvas" class="image-canvas" hidden>
    <div class="image-frame">
      <img id="image-viewer-img" alt="{esc(title)}" draggable="false">
    </div>
  </div>
</div>
<script src="/static/image_viewer.js"></script>
</body>
</html>"""


class KBHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, data_dir: Path, db_path: Path):
        super().__init__(address, handler)
        self.data_dir = data_dir
        self.db_path = db_path
        self.jobs: dict[str, dict] = {}
        self.jobs_lock = threading.Lock()
        self.archive_lock = threading.Lock()


class KBHandler(BaseHTTPRequestHandler):
    server_version = "HTMLKB/1.0"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------------
    # Инфраструктура ответов
    # ------------------------------------------------------------------

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _html(self, status: int, text: str) -> None:
        text = i18n.localize_html(text, i18n.current_lang())
        self._send(
            status,
            text.encode("utf-8"),
            "text/html; charset=utf-8",
            {"Cache-Control": "no-store"},
        )

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(
            status, body, "application/json; charset=utf-8", {"Cache-Control": "no-store"}
        )

    def _redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _redirect_msg(
        self,
        path: str,
        *,
        msg: str | None = None,
        err: str | None = None,
        anchor: str = "",
    ) -> None:
        params: dict[str, str] = {}
        if msg:
            params["msg"] = msg[:300]
        if err:
            params["err"] = err[:300]
        location = path + ("?" + urlencode(params) if params else "")
        if anchor:
            location += "#" + anchor
        self._redirect(location)

    def _error_page(self, status: int, title: str, message: str) -> None:
        content = f"""
<div class="empty-state">
  <div class="empty-icon">⚠️</div>
  <h2>{esc(title)}</h2>
  <p>{esc(message)}</p>
  <p><a class="btn btn-primary" href="/">На главную</a></p>
</div>"""
        self._html(status, render_page(title, content))

    def _read_body(self, limit: int) -> bytes:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return b""
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError("Некорректный Content-Length") from exc
        if length < 0:
            raise ValueError("Некорректный Content-Length")
        if length > limit:
            raise PayloadTooLarge()
        return self.rfile.read(length) if length else b""

    def _read_body_to_temp(self, limit: int, suffix: str = ".zip") -> Path:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ValueError("Не указан размер архива")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError("Некорректный Content-Length") from exc
        if length <= 0:
            raise ValueError("Получен пустой файл")
        if length > limit:
            raise PayloadTooLarge()
        fd, name = tempfile.mkstemp(prefix="kb-upload-", suffix=suffix)
        path = Path(name)
        remaining = length
        try:
            with os.fdopen(fd, "wb") as target:
                while remaining > 0:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Загрузка архива прервана")
                    target.write(chunk)
                    remaining -= len(chunk)
        except Exception:
            try:
                path.unlink()
            except OSError:
                pass
            raise
        return path

    # ---- Фоновые задачи экспорта/импорта ----

    def _purge_jobs_locked(self) -> None:
        now = time.time()
        for job_id, job in list(self.server.jobs.items()):
            if job.get("status") == "running":
                continue
            finished = job.get("finished_ts")
            if finished is not None and now - finished > JOB_TTL_SECONDS:
                path = job.get("path")
                if isinstance(path, Path):
                    try:
                        path.unlink()
                    except OSError:
                        pass
                del self.server.jobs[job_id]
        finished_jobs = sorted(
            (job.get("finished_ts") or 0, job_id)
            for job_id, job in self.server.jobs.items()
            if job.get("status") != "running"
        )
        while len(self.server.jobs) > MAX_JOBS and finished_jobs:
            _, job_id = finished_jobs.pop(0)
            job = self.server.jobs.pop(job_id, None)
            if job:
                path = job.get("path")
                if isinstance(path, Path):
                    try:
                        path.unlink()
                    except OSError:
                        pass

    def _create_job(self, job_type: str, filename: str | None = None) -> str:
        job_id = uuid.uuid4().hex
        if job_type == "export":
            stage, stage_title, message = (
                "prepare",
                "Подготовка списка файлов",
                "Запуск экспорта",
            )
        else:
            stage, stage_title, message = (
                "validate",
                "Проверка архива",
                "Запуск импорта",
            )
        job = {
            "id": job_id,
            "type": job_type,
            "status": "running",
            "stage": stage,
            "stage_title": stage_title,
            "percent": 0,
            "current": None,
            "total": None,
            "processed_bytes": None,
            "total_bytes": None,
            "message": message,
            "error": None,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "finished_at": None,
            "created_ts": time.time(),
            "finished_ts": None,
            "filename": filename,
            "size": None,
            "result": None,
            "path": None,
        }
        with self.server.jobs_lock:
            self._purge_jobs_locked()
            self.server.jobs[job_id] = job
        return job_id

    def _update_job(self, job_id: str, **fields) -> None:
        with self.server.jobs_lock:
            job = self.server.jobs.get(job_id)
            if job is not None and job.get("status") == "running":
                job.update(fields)

    def _fail_job(self, job_id: str, exc: Exception) -> None:
        message = str(exc).strip() or "Операция не выполнена"
        with self.server.jobs_lock:
            job = self.server.jobs.get(job_id)
            if job is not None:
                job.update(
                    {
                        "status": "error",
                        "error": message,
                        "message": message,
                        "finished_at": datetime.now().isoformat(timespec="seconds"),
                        "finished_ts": time.time(),
                    }
                )

    def _progress_callback(self, job_id: str):
        def callback(update: dict) -> None:
            cleaned = dict(update)
            percent = cleaned.get("percent")
            if percent is not None:
                try:
                    cleaned["percent"] = max(0, min(100, int(round(float(percent)))))
                except (TypeError, ValueError):
                    pass
            self._update_job(job_id, **cleaned)

        return callback

    def _public_job(self, job_id: str) -> dict | None:
        with self.server.jobs_lock:
            job = self.server.jobs.get(job_id)
            if job is None:
                return None
            public = {
                key: job.get(key)
                for key in (
                    "id",
                    "type",
                    "status",
                    "stage",
                    "stage_title",
                    "percent",
                    "current",
                    "total",
                    "processed_bytes",
                    "total_bytes",
                    "message",
                    "error",
                    "created_at",
                    "finished_at",
                    "filename",
                    "size",
                )
            }
            result = job.get("result")
            if job.get("type") == "export":
                if result:
                    public["result"] = {
                        "counts": result.get("counts"),
                        "size": result.get("size"),
                    }
                if job.get("status") == "done":
                    public["download_url"] = f"/archive/export/{job_id}/download"
            elif result:
                public["result"] = result
            return public

    def _run_export_job(self, job_id: str, output_path: Path, filename: str) -> None:
        try:
            conn = store.connect(self.server.db_path)
            try:
                result = archive.export_archive(
                    conn,
                    self.server.data_dir,
                    output_path,
                    progress=self._progress_callback(job_id),
                )
            finally:
                conn.close()
            size = int(result.get("size") or output_path.stat().st_size)
            self._update_job(
                job_id,
                status="done",
                stage="done",
                stage_title="Готово",
                percent=100,
                current=None,
                total=None,
                processed_bytes=None,
                total_bytes=None,
                message="Архив готов",
                size=size,
                result=result,
                path=output_path,
                finished_at=datetime.now().isoformat(timespec="seconds"),
                finished_ts=time.time(),
            )
        except (ValueError, FileNotFoundError) as exc:
            try:
                output_path.unlink()
            except OSError:
                pass
            self._fail_job(job_id, exc)
        except Exception as exc:
            try:
                output_path.unlink()
            except OSError:
                pass
            traceback.print_exc()
            self._fail_job(job_id, exc)
        finally:
            self.server.archive_lock.release()

    def _run_import_job(self, job_id: str, tmp_path: Path) -> None:
        try:
            result = archive.import_archive(
                self.server.data_dir,
                tmp_path,
                progress=self._progress_callback(job_id),
            )
            self._update_job(
                job_id,
                status="done",
                stage="done",
                stage_title="Готово",
                percent=100,
                current=None,
                total=None,
                processed_bytes=None,
                total_bytes=None,
                message="База импортирована",
                result=result,
                finished_at=datetime.now().isoformat(timespec="seconds"),
                finished_ts=time.time(),
            )
        except (ValueError, FileNotFoundError) as exc:
            self._fail_job(job_id, exc)
        except Exception as exc:
            traceback.print_exc()
            self._fail_job(job_id, exc)
        finally:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            with self.server.jobs_lock:
                job = self.server.jobs.get(job_id)
                if job is not None and job.get("path"):
                    job["path"] = None
            self.server.archive_lock.release()

    def _form(self) -> dict[str, str]:
        raw = self._read_body(MAX_FORM)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1251", "replace")
        parsed = parse_qs(text, keep_blank_values=True)
        return {k: v[0] for k, v in parsed.items()}

    def _json_body(self, limit: int = MAX_JSON) -> dict:
        raw = self._read_body(limit)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Некорректный JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("Ожидался JSON-объект")
        return data

    def _header_value(self, name: str, default: str = "") -> str:
        value = self.headers.get(name)
        if not value:
            return default
        try:
            return unquote(value)
        except Exception:
            return value

    # ------------------------------------------------------------------
    # GET
    # ------------------------------------------------------------------

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        conn = store.connect(self.server.db_path)
        try:
            self._handle_get(conn)
        except PayloadTooLarge:
            self._error_page(413, "Слишком большой запрос", "Файл превышает допустимый размер.")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            try:
                self._error_page(500, "Внутренняя ошибка", "Что-то пошло не так. Подробности — в логе сервера.")
            except Exception:
                pass
        finally:
            conn.close()

    def _handle_get(self, conn) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path
        query = parse_qs(parsed.query, keep_blank_values=True)

        if path == "/":
            self._page_home(conn, query)
        elif path == "/search":
            self._page_search(conn, query)
        elif path == "/sections":
            self._page_sections(conn, query)
        elif path == "/settings":
            self._page_settings(conn, query)
        elif path == "/note/new":
            self._page_note_editor(conn, query, None)
        elif path == "/archive/export":
            self._export_archive(conn)
        elif path == "/add":
            self._page_add(conn, query)
        elif path == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
        elif path == "/i18n.js":
            body = i18n.js_bundle(i18n.current_lang())
            self._send(
                200,
                body.encode("utf-8"),
                "application/javascript; charset=utf-8",
                {"Cache-Control": "no-store"},
            )
        elif path.startswith("/static/"):
            self._serve_static(path[len("/static/"):])
        else:
            m = re.fullmatch(r"/api/article/(\d+)/attachments", path)
            if m:
                self._api_article_attachments(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/open/(\d+)", path)
            if m:
                self._serve_open_page(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/note/(\d+)/edit", path)
            if m:
                self._page_note_editor(conn, query, int(m.group(1)))
                return
            m = re.fullmatch(r"/api/archive/jobs/([0-9a-f]{32})", path)
            if m:
                self._api_archive_job_status(m.group(1))
                return
            m = re.fullmatch(r"/archive/export/([0-9a-f]{32})/download", path)
            if m:
                self._download_export_job(m.group(1))
                return
            m = re.fullmatch(r"/article/(\d+)", path)
            if m:
                self._page_article(conn, query, int(m.group(1)))
                return
            m = re.fullmatch(r"/(view|raw)/(\d+)", path)
            if m:
                self._serve_article_html(
                    conn,
                    int(m.group(2)),
                    embed=(m.group(1) == "view"),
                    open_embed=qget(query, "open") == "1",
                )
                return
            m = re.fullmatch(r"/file/(\d+)", path)
            if m:
                self._serve_file(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/download/(\d+)", path)
            if m:
                self._serve_article_download(conn, int(m.group(1)))
                return
            self._html(404, _not_found_page())

    def _serve_static(self, name: str) -> None:
        try:
            rel = Path(unquote(name))
            if rel.is_absolute() or any(part in ("", ".", "..") for part in rel.parts):
                raise ValueError("bad path")
            path = (STATIC_DIR / rel).resolve()
            path.relative_to(STATIC_DIR)
        except (ValueError, OSError):
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        if not path.is_file():
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        try:
            body = path.read_bytes()
        except OSError:
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        suffix = path.suffix.lower()
        if suffix in (".js", ".mjs"):
            content_type = "application/javascript; charset=utf-8"
        elif suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif suffix == ".bcmap":
            content_type = "application/octet-stream"
        else:
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        cache = (
            "public, max-age=3600"
            if rel.parts and rel.parts[0] in ("pdfjs", "umo")
            else "no-cache"
        )
        self._send(200, body, content_type, {"Cache-Control": cache})

    def _page_home(self, conn, query) -> None:
        msg = qget(query, "msg") or None
        err = qget(query, "err") or None
        categories = store.list_categories(conn)
        tops, children_by_parent = store.category_tree(conn)
        articles = store.list_articles(conn)
        st = store.stats(conn)
        section_colors = user_settings.load_settings()["section_colors"]

        by_category: dict[int | None, list] = defaultdict(list)
        for article in articles:
            by_category[article["category_id"]].append(article)

        selected_key = qget(query, "category").strip()
        selected_top = None
        selected_sub = None
        selected_none = False
        if selected_key == "none":
            selected_none = True
        elif selected_key.isdigit():
            chosen = store.get_category(conn, int(selected_key))
            if chosen:
                if chosen["parent_id"] is None:
                    selected_top = chosen
                else:
                    selected_top = store.get_category(conn, int(chosen["parent_id"]))
                    selected_sub = chosen
        if selected_top is not None:
            sub_key = qget(query, "sub").strip()
            if sub_key.isdigit():
                candidate = store.get_category(conn, int(sub_key))
                if candidate and candidate["parent_id"] == selected_top["id"]:
                    selected_sub = candidate

        top_children: dict[int, list] = {}
        top_articles: dict[int, list] = {}
        for top in tops:
            top_id = int(top["id"])
            kids = children_by_parent.get(top_id, [])
            top_children[top_id] = kids
            ids = {top_id} | {int(kid["id"]) for kid in kids}
            top_articles[top_id] = [a for a in articles if a["category_id"] in ids]

        # Сверху — только разделы верхнего уровня. Подразделы видны внутри раздела.
        uncategorized = by_category.get(None, [])
        chips: list[str] = []
        for top in tops:
            top_id = int(top["id"])
            count = len(top_articles[top_id])
            active = selected_top is not None and int(selected_top["id"]) == top_id
            active_cls = " is-active" if active else ""
            current_attr = ' aria-current="page"' if active else ""
            chip_style = section_style(top_id, top["name"], section_colors)
            chips.append(
                f'<a class="section-chip{active_cls}" style="{chip_style}" '
                f'href="/?category={top_id}"{current_attr}>'
                f'<span class="dot"></span>{esc(top["name"])}'
                f'<span class="count">{count}</span></a>'
            )
        if uncategorized:
            active = selected_none
            active_cls = " is-active" if active else ""
            current_attr = ' aria-current="page"' if active else ""
            none_style = section_style(None, "Без раздела", section_colors, hue=215)
            chips.append(
                f'<a class="section-chip{active_cls}" style="{none_style}" '
                f'href="/?category=none"{current_attr}>'
                f'<span class="dot"></span>Без раздела'
                f'<span class="count">{len(uncategorized)}</span></a>'
            )

        selected_html = ""
        if selected_top is not None:
            top_id = int(selected_top["id"])
            combined = top_articles[top_id]
            subs = top_children[top_id]
            active_sub_id = int(selected_sub["id"]) if selected_sub is not None else None
            shown_articles = (
                by_category.get(active_sub_id, []) if active_sub_id is not None else combined
            )
            after_head = ""
            if subs:
                sub_links: list[str] = []
                all_active = active_sub_id is None
                sub_cls = " is-active" if all_active else ""
                sub_cur = ' aria-current="page"' if all_active else ""
                all_style = section_style(
                    int(selected_top["id"]), selected_top["name"], section_colors
                )
                sub_links.append(
                    f'<a class="subnav-chip{sub_cls}" style="{all_style}" '
                    f'href="/?category={top_id}"{sub_cur}>'
                    f'Все<span class="count">{len(combined)}</span></a>'
                )
                for sub in subs:
                    sub_id = int(sub["id"])
                    active = active_sub_id == sub_id
                    sub_cls = " is-active" if active else ""
                    sub_cur = ' aria-current="page"' if active else ""
                    sub_style = section_style(
                        sub_id, sub["name"], section_colors
                    )
                    sub_links.append(
                        f'<a class="subnav-chip{sub_cls}" style="{sub_style}" '
                        f'href="/?category={top_id}&amp;sub={sub_id}"{sub_cur}>'
                        f'{esc(sub["name"])}'
                        f'<span class="count">{len(by_category.get(sub_id, []))}</span></a>'
                    )
                after_head = (
                    '<nav class="subnav" aria-label="Подразделы">'
                    + "".join(sub_links)
                    + "</nav>"
                )
            selected_html = _group_section(
                selected_top,
                shown_articles,
                categories,
                total_count=len(combined),
                after_head=after_head,
                section_colors=section_colors,
            )
        elif selected_none:
            selected_html = _group_section(
                None, uncategorized, categories, section_colors=section_colors
            )

        if not articles and not categories:
            areas_html = _empty_state()
        else:
            areas_html = ""
            if chips:
                areas_html += (
                    '<nav class="section-list" aria-label="Разделы">'
                    + "".join(chips)
                    + "</nav>"
                )
            if selected_html:
                areas_html += selected_html
            else:
                areas_html += (
                    '<div class="section-prompt">Выберите раздел выше, '
                    "чтобы открыть список статей.</div>"
                )

        note_params: list[str] = []
        if selected_top is not None:
            note_params.append(f"category={int(selected_top['id'])}")
            if selected_sub is not None:
                note_params.append(f"sub={int(selected_sub['id'])}")
        elif selected_none:
            note_params.append("category=none")
        note_new_href = "/note/new" + (
            "?" + "&amp;".join(note_params) if note_params else ""
        )

        content = f"""
<section class="hero">
  <div class="hero-text">
    <h1>База знаний</h1>
    <p class="sub">Сохранённые HTML-страницы, PDF-документы, изображения и собственные заметки, разложенные по областям знаний. Внутри — полнотекстовый поиск и ссылки на связанные материалы.</p>
  </div>
  <div class="hero-stats">
    <span>Статей: <b>{st["articles"]}</b></span>
    {f'<span>PDF: <b>{st["pdfs"]}</b></span>' if st["pdfs"] else ''}
    {f'<span>Изображений: <b>{st["images"]}</b></span>' if st["images"] else ''}
    {f'<span>Заметок: <b>{st["notes"]}</b></span>' if st.get("notes") else ''}
    <span>Разделов: <b>{st["categories"]}</b></span>
    <span>Объём: <b>{human_size(st["bytes"])}</b></span>
  </div>
</section>

<form class="big-search" action="/search" method="get" role="search">
  <input type="search" name="q" placeholder="Поиск по HTML, PDF, заметкам и тегам изображений: например, «резервное копирование»" aria-label="Поиск по базе знаний">
  <button class="btn btn-primary" type="submit">Найти</button>
</form>

<div class="section-bar">
  <h2 class="section-title">Области знаний</h2>
  <div class="section-bar-actions">
    <a class="btn btn-primary" href="{note_new_href}">+ Новая заметка</a>
    <a class="btn" href="/settings" title="Тема, цвета разделов и настройки сервера">⚙ Настройки</a>
    <a class="btn" href="/sections" title="Настройка разделов и подразделов">⚙ Настройка разделов</a>
  </div>
</div>

{areas_html}
"""
        self._html(200, render_page("Главная", content, active="home", msg=msg, err=err))

    def _page_sections(self, conn, query) -> None:
        msg = qget(query, "msg") or None
        err = qget(query, "err") or None
        categories = store.list_categories(conn)
        tops, children_by_parent = store.category_tree(conn)
        articles = store.list_articles(conn)
        section_colors = user_settings.load_settings()["section_colors"]
        by_category: dict[int | None, list] = defaultdict(list)
        for article in articles:
            by_category[article["category_id"]].append(article)
        uncategorized_count = len(by_category.get(None, []))

        blocks: list[str] = []
        for top in tops:
            top_id = int(top["id"])
            kids = children_by_parent.get(top_id, [])
            top_total = len(by_category.get(top_id, [])) + sum(
                len(by_category.get(int(kid["id"]), [])) for kid in kids
            )
            child_rows: list[str] = []
            for child in kids:
                child_id = int(child["id"])
                child_count = len(by_category.get(child_id, []))
                child_style = section_style(child_id, child["name"], section_colors)
                child_rows.append(
                    f"""
<div class="subsection-row" style="{child_style}">
  <div class="subsection-name">
    <span class="sub-arrow">↳</span>
    <a href="/?category={top_id}&amp;sub={child_id}">{esc(child["name"])}</a>
    <span class="count">{child_count}</span>
  </div>
  <div class="group-actions">
    <button type="button" class="icon-btn js-cat-rename" data-id="{child_id}"
            data-name="{esc(child["name"])}" title="Переименовать подраздел"
            aria-label="Переименовать подраздел «{esc(child["name"])}»">✎</button>
    <button type="button" class="icon-btn danger js-cat-delete" data-id="{child_id}"
            data-name="{esc(child["name"])}" title="Удалить подраздел"
            aria-label="Удалить подраздел «{esc(child["name"])}»">{ICON_TRASH}</button>
  </div>
</div>"""
                )
            subs_html = (
                "".join(child_rows)
                if child_rows
                else '<p class="muted subs-empty">Подразделов пока нет.</p>'
            )
            group_style = section_style(top_id, top["name"], section_colors)
            blocks.append(
                f"""
<section class="settings-group" style="{group_style}">
  <div class="group-head">
    <h2 class="group-title">
      <span class="dot"></span>
      <a class="settings-title-link" href="/?category={top_id}">{esc(top["name"])}</a>
      <span class="count">{top_total}</span>
    </h2>
    <div class="group-actions">
      <button type="button" class="icon-btn js-cat-rename" data-id="{top_id}"
              data-name="{esc(top["name"])}" title="Переименовать раздел"
              aria-label="Переименовать раздел «{esc(top["name"])}»">✎</button>
      <button type="button" class="icon-btn danger js-cat-delete" data-id="{top_id}"
              data-name="{esc(top["name"])}" title="Удалить раздел"
              aria-label="Удалить раздел «{esc(top["name"])}»">{ICON_TRASH}</button>
    </div>
  </div>
  <div class="subsections">{subs_html}</div>
  <form class="sub-add-form" method="post" action="/sections/{top_id}/subsections">
    <input type="text" name="name" maxlength="80" placeholder="Название подраздела" required
           aria-label="Название подраздела в разделе {esc(top["name"])}">
    <button class="btn btn-sm" type="submit">+ Добавить подраздел</button>
  </form>
</section>"""
            )

        if blocks:
            groups_html = "".join(blocks)
        else:
            groups_html = (
                '<div class="section-prompt">Разделов пока нет. '
                "Создайте первый раздел в форме выше.</div>"
            )
        uncat_html = (
            f'<p class="settings-uncat">Материалов без раздела: '
            f'<a href="/?category=none">{uncategorized_count}</a></p>'
            if uncategorized_count
            else ""
        )
        backup_html = """
<section class="settings-backup" aria-label="Резервная копия базы">
  <div class="backup-info">
    <h2>Резервная копия базы</h2>
    <p class="muted">ZIP-архив со всеми файлами и сведениями о разделах, подразделах, тегах, ссылках и вложениях. Импорт из архива полностью заменяет текущую базу.</p>
  </div>
  <div class="backup-actions">
    <a class="btn btn-primary" href="/archive/export" id="archive-export-btn">Скачать ZIP</a>
    <label class="btn backup-import-btn" id="archive-import-label" for="archive-import-input">Импортировать ZIP…
      <input type="file" id="archive-import-input" accept=".zip,application/zip" hidden>
    </label>
  </div>
  <div id="archive-progress" class="archive-progress" hidden>
    <div class="archive-progress-head">
      <span id="archive-progress-title"></span>
      <span class="percent" id="archive-progress-percent">0%</span>
    </div>
    <div class="archive-progress-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
      <div class="archive-progress-fill" id="archive-progress-fill"></div>
    </div>
    <div class="archive-progress-detail" id="archive-progress-detail"></div>
    <ol class="archive-steps" id="archive-steps"></ol>
  </div>
</section>
"""
        content = f"""
<div class="crumbs"><a href="/">← На главную</a></div>
<section class="page-head">
  <h1>Настройка разделов и подразделов</h1>
  <p class="sub">На главной показываются только разделы верхнего уровня, а подразделы — внутри выбранного раздела. Удаление раздела удаляет и его подразделы; материалы при этом остаются в базе и переходят в «Без раздела».</p>
</section>

{backup_html}

<section class="settings-create">
  <h2>Новый раздел</h2>
  <form class="new-cat" method="post" action="/sections">
    <input type="text" name="name" maxlength="80" placeholder="Название раздела" required aria-label="Название нового раздела">
    <button class="btn btn-primary" type="submit">+ Создать раздел</button>
  </form>
  {uncat_html}
</section>

<div class="settings-list">{groups_html}</div>
"""
        self._html(200, render_page("Настройка разделов", content, msg=msg, err=err))

    def _page_search(self, conn, query) -> None:
        q = qget(query, "q").strip()
        msg = qget(query, "msg") or None
        err = qget(query, "err") or None
        categories = store.list_categories(conn)
        cat_raw = qget(query, "category").strip()
        selected_cat: int | None = None
        filter_category_ids: list[int] | None = None
        if cat_raw.isdigit():
            chosen_cat = store.get_category(conn, int(cat_raw))
            if chosen_cat:
                selected_cat = int(chosen_cat["id"])
                filter_category_ids = store.category_ids_with_subs(conn, selected_cat)

        stems: list[str] = []
        results: list = []
        if q:
            stems, results = search_articles(
                conn, q, category_ids=filter_category_ids, limit=100
            )

        search_options = '<option value="">Все разделы</option>' + _category_select_options(
            categories,
            selected_cat,
            include_new=False,
            include_uncategorized=False,
        )

        if q:
            count_text = (
                f"Найдено статей: {len(results)}"
                if results
                else "Ничего не найдено"
            )
            if results:
                cards = "\n".join(_search_result_card(r, stems) for r in results)
                results_html = f'<div class="results">{cards}</div>'
            else:
                results_html = """
<div class="empty-state compact">
  <div class="empty-icon">🔎</div>
  <h2>Ничего не найдено</h2>
  <p>Попробуйте изменить запрос, использовать более общее слово или выбрать другой раздел.</p>
</div>"""
        else:
            count_text = "Введите запрос"
            results_html = """
<div class="search-tips">
  <h2>Как искать</h2>
  <ul>
    <li>Поиск идёт по заголовкам, тегам и полному тексту сохранённых HTML-страниц и PDF-документов.</li>
    <li>Изображения JPG/PNG ищутся по названию и тегам — содержимое картинок не распознаётся, поэтому им стоит назначать теги.</li>
    <li>Учитываются русские и английские словоформы: запрос «нейросеть» найдёт «нейросети» и «нейросетей».</li>
    <li>Несколько слов ищутся одновременно (как «И»): «linux резервное копирование».</li>
    <li>Результаты можно отфильтровать по области знаний в форме выше.</li>
  </ul>
</div>"""

        content = f"""
<section class="page-head">
  <h1>Поиск по базе знаний</h1>
</section>

<form class="search-page-form" action="/search" method="get" role="search">
  <input type="search" name="q" value="{esc(q)}" placeholder="Что искать?" autofocus aria-label="Поисковый запрос">
  <select name="category" aria-label="Раздел">
    {search_options}
  </select>
  <button class="btn btn-primary" type="submit">Найти</button>
</form>

<div class="search-summary">{esc(count_text)}</div>
{results_html}
"""
        self._html(
            200,
            render_page("Поиск", content, active="search", query=q, msg=msg, err=err),
        )

    def _runtime_server_info(self):
        prefs = user_settings.load_settings()
        controller = getattr(self.server, "controller", None)
        if controller is not None:
            host = controller.host
            port = int(controller.port)
            lan = bool(controller.lan)
            addresses = controller.address_items()
            return prefs, controller, host, port, lan, addresses
        host = str(self.server.server_address[0])
        port = int(self.server.server_address[1])
        lan = host not in desktop_loopback_hosts()
        if host in ("0.0.0.0", "::", ""):
            addresses = [("Адрес", f"http://127.0.0.1:{port}/")]
            if lan:
                from . import desktop

                ips = desktop.lan_addresses()
                if ips:
                    for ip in ips:
                        addresses.append(("В сети", f"http://{ip}:{port}/"))
                else:
                    addresses.append(("В сети", "IP-адрес не определён"))
        elif host in desktop_loopback_hosts():
            addresses = [("Адрес", f"http://127.0.0.1:{port}/")]
        else:
            shown = f"[{host}]" if ":" in host and not host.startswith("[") else host
            addresses = [("Адрес", f"http://{shown}:{port}/")]
        return prefs, None, host, port, lan, addresses

    def _page_settings(self, conn, query) -> None:
        msg = qget(query, "msg") or None
        err = qget(query, "err") or None
        prefs, controller, host, port, lan, addresses = self._runtime_server_info()
        try:
            storage_dir = str(Path(self.server.data_dir).expanduser().resolve())
        except OSError:
            storage_dir = str(self.server.data_dir)
        categories = store.list_categories(conn)
        tops, children_by_parent = store.category_tree(conn)
        colors = prefs["section_colors"]
        theme = prefs["theme"]

        language = prefs["language"]
        light_checked = " checked" if theme == "light" else ""
        dark_checked = " checked" if theme == "dark" else ""
        ru_checked = " checked" if language == "ru" else ""
        en_checked = " checked" if language == "en" else ""

        # Список разделов и подразделов для настройки цвета подсветки.
        color_rows: list[str] = []

        def color_row(key: str, label: str, hue: int, is_sub: bool = False) -> str:
            current = colors.get(key) or default_section_color(hue)
            sub_cls = " is-sub" if is_sub else ""
            return f"""
<div class="color-row{sub_cls}" data-color-key="{esc(key)}">
  <span class="color-dot" style="--section-color:{current}"></span>
  <span class="color-name">{esc(label)}</span>
  <input type="color" name="color_{esc(key)}" value="{current}" aria-label="Цвет подсветки раздела «{esc(label)}»">
</div>"""

        for top in tops:
            top_id = int(top["id"])
            color_rows.append(
                color_row(str(top_id), top["name"], hue_for(top["name"]))
            )
            for child in children_by_parent.get(top_id, []):
                child_id = int(child["id"])
                color_rows.append(
                    color_row(
                        str(child_id),
                        f"{top['name']} / {child['name']}",
                        hue_for(child["name"]),
                        is_sub=True,
                    )
                )
        color_rows.append(
            color_row("none", "Без раздела", 215)
        )
        colors_html = (
            '<div class="color-list">' + "".join(color_rows) + "</div>"
            if color_rows
            else '<p class="muted">Разделов пока нет — создайте их на странице «Настройка разделов».</p>'
        )

        address_lines = []
        for label, url in addresses:
            if url.startswith("http"):
                link = (
                    f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">'
                    f'{esc(url)}</a>'
                )
            else:
                link = f'<span class="muted">{esc(url)}</span>'
            address_lines.append(
                f'<li><span class="address-kind">{esc(label)}:</span> {link}</li>'
            )
        address_html = '<ul class="address-list">' + "".join(address_lines) + "</ul>"
        local_url = addresses[0][1]
        lan_checked = " checked" if lan else ""
        managed = controller is not None
        server_hint = (
            "Изменения применяются сразу: сервер перезапускается на новом порту, "
            "и страница откроется по новому адресу. Эти же настройки доступны в меню трея."
            if managed
            else "Сервер запущен без динамического управления: изменения сохранятся "
            "в настройках и вступят в силу после перезапуска <code>./kb serve</code>."
        )
        config_file = str(user_settings.config_path())
        content = f"""
<section class="page-head">
  <h1>Настройки</h1>
  <p class="sub">Тема оформления, цвет подсветки кнопок разделов, порт и доступ из локальной сети.</p>
</section>

<div class="settings-toolbar">
  <a class="btn" href="/sections">⚙ Разделы и подразделы</a>
  <a class="btn" href="/">← На главную</a>
</div>

<section class="panel settings-panel" id="appearance" aria-labelledby="appearance-title">
  <div class="panel-head">
    <h2 id="appearance-title">Оформление</h2>
    <span class="muted">тема интерфейса и цвет кнопок разделов</span>
  </div>
  <form method="post" action="/settings/appearance">
    <div class="theme-options" role="radiogroup" aria-label="Тема оформления">
      <label class="theme-option">
        <input type="radio" name="theme" value="light"{light_checked}>
        <span class="theme-card theme-card-light" aria-hidden="true">
          <span class="theme-card-bar"></span>
          <span class="theme-card-line"></span>
          <span class="theme-card-line short"></span>
        </span>
        <span class="theme-option-name">Светлая тема</span>
      </label>
      <label class="theme-option">
        <input type="radio" name="theme" value="dark"{dark_checked}>
        <span class="theme-card theme-card-dark" aria-hidden="true">
          <span class="theme-card-bar"></span>
          <span class="theme-card-line"></span>
          <span class="theme-card-line short"></span>
        </span>
        <span class="theme-option-name">Тёмная тема</span>
      </label>
    </div>

    <h3 class="settings-subhead">Язык интерфейса</h3>
    <div class="language-options" role="radiogroup" aria-label="Язык интерфейса">
      <label class="theme-option language-option">
        <input type="radio" name="language" value="ru"{ru_checked}>
        <span class="language-badge">RU</span>
        <span class="theme-option-name">Русский</span>
      </label>
      <label class="theme-option language-option">
        <input type="radio" name="language" value="en"{en_checked}>
        <span class="language-badge">EN</span>
        <span class="theme-option-name">English</span>
      </label>
    </div>

    <h3 class="settings-subhead">Цвет подсветки кнопок разделов</h3>
    <p class="hint">Выберите цвет для каждого раздела и подраздела — он используется для точки, рамки и подсветки кнопки раздела на главной, а также для заголовка раздела.</p>
    {colors_html}

    <div class="settings-actions">
      <button class="btn btn-primary" type="submit">Сохранить оформление</button>
    </div>
  </form>
</section>

<section class="panel settings-panel" id="server" aria-labelledby="server-title">
  <div class="panel-head">
    <h2 id="server-title">Сервер и доступ из локальной сети</h2>
    <span class="muted">как в меню трея</span>
  </div>

  <div class="server-current">
    <div class="server-current-label">Приложение сейчас работает по адресу:</div>
    {address_html}
  </div>

  <form method="post" action="/settings/server" class="server-form">
    <label class="server-field">
      <span>Порт для открытия в браузере</span>
      <input type="number" name="port" min="1" max="65535" value="{port}" required>
    </label>
    <label class="server-toggle">
      <input type="checkbox" name="lan" value="1"{lan_checked}>
      <span>
        <strong>Доступ из локальной сети</strong>
        <small>Сейчас сервер слушает <code>{esc(host)}:{port}</code>. Включённый доступ открывает приложение по адресу <code>0.0.0.0</code> для других устройств в сети; выключенный — только <code>127.0.0.1</code> на этом компьютере.</small>
      </span>
    </label>
    <div class="settings-actions">
      <button class="btn btn-primary" type="submit">Применить</button>
      <a class="btn" href="{esc(local_url)}" target="_blank" rel="noopener noreferrer">Открыть в браузере ↗</a>
    </div>
  </form>

  <p class="hint">{server_hint}</p>
  <p class="settings-meta">Файл настроек: <code>{esc(config_file)}</code></p>
</section>

<section class="panel settings-panel" id="storage" aria-labelledby="storage-title">
  <div class="panel-head">
    <h2 id="storage-title">Хранение базы</h2>
    <span class="muted">где хранятся база, статьи, разделы, теги и вложения</span>
  </div>

  <div class="server-current">
    <div class="server-current-label">Текущая папка хранения базы:</div>
    <div class="storage-path"><code>{esc(storage_dir)}</code></div>
    <p class="hint">Здесь находятся <code>kb.sqlite3</code> (разделы, статьи, теги и заметки) и папки <code>articles/</code> и <code>files/</code>. В AppImage эта папка всегда находится вне приложения.</p>
  </div>

  <form method="post" action="/settings/data-dir" class="storage-form">
    <label class="server-field storage-field">
      <span>Папка для хранения базы</span>
      <input type="text" name="data_dir" value="{esc(storage_dir)}" placeholder="~/html-kb-data" spellcheck="false" autocomplete="off" required>
    </label>
    <p class="hint">Если указать несуществующую или пустую папку — текущая база (kb.sqlite3, articles и files) будет перенесена туда. Если в папке уже есть <code>kb.sqlite3</code> — приложение подключится к существующей базе. Путь сохраняется в настройках и используется при следующих запусках.</p>
    <div class="settings-actions">
      <button class="btn btn-primary" type="submit">Применить место хранения</button>
    </div>
  </form>
</section>
"""
        self._html(
            200,
            render_page("Настройки", content, active="settings", msg=msg, err=err),
        )

    def _post_settings_data_dir(self, conn) -> None:
        form = self._form()
        raw = (form.get("data_dir") or "").strip()
        if not raw:
            self._redirect_msg("/settings", err="Укажите папку для хранения базы", anchor="storage")
            return
        raw = os.path.expandvars(raw)
        try:
            entered = Path(raw).expanduser()
            if not entered.is_absolute():
                self._redirect_msg(
                    "/settings",
                    err="Укажите абсолютный путь к папке для хранения базы",
                    anchor="storage",
                )
                return
            target = entered.resolve()
            current = Path(self.server.data_dir).expanduser().resolve()
        except (OSError, RuntimeError) as exc:
            self._redirect_msg("/settings", err=f"Некорректный путь: {exc}", anchor="storage")
            return

        if target == current:
            try:
                user_settings.save_data_dir(str(target))
            except Exception as exc:  # noqa: BLE001
                self._redirect_msg("/settings", err=f"Не удалось сохранить настройки: {exc}", anchor="storage")
                return
            self._redirect_msg("/settings", msg="Путь хранения базы не изменился", anchor="storage")
            return

        # Нельзя переносить/подключать папку внутри самой себя или её родителя.
        try:
            if target.is_relative_to(current) or current.is_relative_to(target):
                self._redirect_msg(
                    "/settings",
                    err="Новая папка не должна находиться внутри текущей папки базы или содержать её",
                    anchor="storage",
                )
                return
        except ValueError:
            pass

        try:
            if target.exists() and not target.is_dir():
                self._redirect_msg(
                    "/settings", err="Указанный путь не является папкой", anchor="storage"
                )
                return
        except OSError as exc:
            self._redirect_msg("/settings", err=f"Не удалось проверить папку: {exc}", anchor="storage")
            return

        existing_db = (target / "kb.sqlite3").is_file()
        moved = False
        if not existing_db:
            if target.exists():
                try:
                    if any(target.iterdir()):
                        self._redirect_msg(
                            "/settings",
                            err="Папка не пуста и не содержит базу kb.sqlite3",
                            anchor="storage",
                        )
                        return
                except OSError as exc:
                    self._redirect_msg(
                        "/settings", err=f"Не удалось прочитать папку: {exc}", anchor="storage"
                    )
                    return
            try:
                target.mkdir(parents=True, exist_ok=True)
                probe = target / f".kb-write-test-{os.getpid()}"
                probe.write_bytes(b"")
                probe.unlink()
            except OSError as exc:
                self._redirect_msg(
                    "/settings", err=f"Нет прав на запись в папку: {exc}", anchor="storage"
                )
                return
            moved_entries: list[str] = []
            try:
                for entry in list(current.iterdir()):
                    shutil.move(str(entry), str(target / entry.name))
                    moved_entries.append(entry.name)
            except Exception as exc:  # noqa: BLE001
                # Пытаемся вернуть уже перенесённые файлы обратно.
                for name in reversed(moved_entries):
                    try:
                        shutil.move(str(target / name), str(current / name))
                    except Exception:
                        pass
                self._redirect_msg(
                    "/settings",
                    err=f"Не удалось перенести базу: {exc}",
                    anchor="storage",
                )
                return
            moved = True

        new_data_dir = target
        new_db_path = target / "kb.sqlite3"
        try:
            self.server.data_dir = new_data_dir
            self.server.db_path = new_db_path
            controller = getattr(self.server, "controller", None)
            if controller is not None:
                controller.data_dir = new_data_dir
                controller.db_path = new_db_path
            user_settings.save_data_dir(str(new_data_dir))
        except Exception as exc:  # noqa: BLE001
            if moved:
                for entry in list(target.iterdir()):
                    try:
                        shutil.move(str(entry), str(current / entry.name))
                    except Exception:
                        pass
                self.server.data_dir = current
                self.server.db_path = current / "kb.sqlite3"
                controller = getattr(self.server, "controller", None)
                if controller is not None:
                    controller.data_dir = current
                    controller.db_path = current / "kb.sqlite3"
            self._redirect_msg(
                "/settings", err=f"Не удалось сохранить место хранения: {exc}", anchor="storage"
            )
            return

        if moved:
            msg = f"База перенесена в новую папку: {new_data_dir}"
        else:
            msg = f"Подключена существующая база: {new_data_dir}"
        self._redirect_msg("/settings", msg=msg, anchor="storage")

    def _post_settings_appearance(self, conn) -> None:
        form = self._form()
        theme = (form.get("theme") or "light").strip().lower()
        if theme not in user_settings.THEMES:
            self._redirect_msg("/settings", err="Неизвестная тема оформления", anchor="appearance")
            return
        colors: dict[str, str] = {}
        cats = store.list_categories(conn)
        entries: list[tuple[str, int]] = []
        for cat in cats:
            entries.append((str(int(cat["id"])), hue_for(cat["name"])))
        entries.append(("none", 215))
        for key, hue in entries:
            raw = (form.get(f"color_{key}") or "").strip()
            if not raw:
                continue
            if not user_settings.COLOR_RE.fullmatch(raw):
                self._redirect_msg(
                    "/settings", err="Некорректный цвет раздела", anchor="appearance"
                )
                return
            normalized = raw.lower()
            if normalized != default_section_color(hue):
                colors[key] = normalized
        current_language = user_settings.load_settings()["language"]
        raw_language = (form.get("language") or "").strip().lower()
        language = raw_language if raw_language else current_language
        if language not in user_settings.LANGUAGES:
            self._redirect_msg("/settings", err="Неизвестный язык интерфейса", anchor="appearance")
            return
        try:
            user_settings.save_appearance(theme, colors, language=language)
        except ValueError as exc:
            self._redirect_msg("/settings", err=str(exc), anchor="appearance")
            return
        controller = getattr(self.server, "controller", None)
        if controller is not None:
            try:
                controller.notify_changed()
            except Exception:
                pass
        self._redirect_msg("/settings", msg="Оформление сохранено", anchor="appearance")

    def _post_settings_server(self, conn) -> None:
        form = self._form()
        raw_port = (form.get("port") or "").strip()
        try:
            port = int(raw_port)
        except ValueError:
            port = 0
        if not 1 <= port <= 65535:
            self._redirect_msg(
                "/settings",
                err="Порт должен быть целым числом от 1 до 65535",
                anchor="server",
            )
            return
        lan = form.get("lan") in ("1", "on", "true", "yes")
        controller = getattr(self.server, "controller", None)
        if controller is not None:
            old_port = controller.port
            try:
                controller.apply(port, lan)
            except Exception as exc:
                self._redirect_msg("/settings", err=str(exc), anchor="server")
                return
            if port != old_port:
                target = controller.primary_url().rstrip("/") + "/settings"
                self._redirect_msg(target, msg="Настройки сервера применены", anchor="server")
            else:
                self._redirect_msg("/settings", msg="Настройки сервера применены", anchor="server")
            return
        user_settings.save_settings(port, lan)
        self._redirect_msg(
            "/settings",
            msg="Настройки сохранены. Изменения порта и доступа из локальной сети вступят в силу после перезапуска сервера.",
            anchor="server",
        )

    def _page_add(self, conn, query) -> None:
        msg = qget(query, "msg") or None
        err = qget(query, "err") or None
        categories = store.list_categories(conn)
        category_options = _category_select_options(
            categories,
            None,
            include_new=False,
            include_uncategorized=True,
        )
        content = f"""
<section class="page-head">
  <h1>Добавить HTML, PDF или изображения</h1>
  <p class="sub">Перетащите HTML-файлы из SingleFile, PDF-документы или изображения JPG/PNG — либо выберите их вручную. Дубликаты по содержимому будут пропущены.</p>
</section>

<section class="upload-settings" aria-label="Настройки загружаемых материалов">
  <label class="upload-field upload-field-category">
    <span>Раздел <small>куда поместить</small></span>
    <select id="upload-category" aria-label="Раздел для загружаемых материалов">
      {category_options}
    </select>
  </label>
  <label class="upload-field upload-field-tags">
    <span>Теги <small>через запятую</small></span>
    <input type="text" id="upload-tags" maxlength="600" placeholder="например: linux, сети, howto" aria-label="Теги для загружаемых материалов">
  </label>
</section>

<div id="dropzone" class="dropzone" tabindex="0" role="button" aria-label="Выбрать HTML, PDF или изображения или перетащить их сюда">
  <div class="drop-icon">📄</div>
  <p><strong>Перетащите HTML, PDF или JPG/PNG сюда</strong><br>или нажмите, чтобы выбрать</p>
  <input type="file" id="html-files" accept=".html,.htm,.pdf,.jpg,.jpeg,.png,text/html,application/pdf,image/jpeg,image/png" multiple hidden>
</div>

<div id="upload-results" class="upload-results" aria-live="polite"></div>

<p class="hint">Выбранный раздел и теги применяются ко всем файлам из текущей загрузки (для уже существующих дубликатов — дополняют их). Файлы копируются в папку <code>data/</code> приложения; оригиналы остаются на месте. Текст PDF извлекается для поиска через <code>poppler-utils</code>. Изображения ищутся по названию и тегам. После загрузки материалы можно перенести в другой раздел на главной.</p>
"""
        self._html(200, render_page("Добавить HTML", content, msg=msg, err=err))

    def _page_note_editor(self, conn, query, note_id: int | None) -> None:
        categories = [
            {
                "id": int(c["id"]),
                "name": c["name"],
                "parent_id": int(c["parent_id"]) if c["parent_id"] is not None else None,
            }
            for c in store.list_categories(conn)
        ]
        if note_id is None:
            category_id: int | None = None
            cat_raw = qget(query, "category").strip()
            sub_raw = qget(query, "sub").strip()
            if cat_raw.isdigit():
                chosen = store.get_category(conn, int(cat_raw))
                if chosen:
                    category_id = int(chosen["id"])
                    if chosen["parent_id"] is None and sub_raw.isdigit():
                        sub = store.get_category(conn, int(sub_raw))
                        if sub and sub["parent_id"] == chosen["id"]:
                            category_id = int(sub["id"])
            config = {
                "mode": "new",
                "noteId": None,
                "title": "",
                "content": "",
                "categoryId": category_id,
                "tags": "",
                "categories": categories,
                "cancelUrl": "/",
            }
            page_title = "Новая заметка"
        else:
            article = store.get_article(conn, note_id)
            if not article or article["format"] != "note":
                self._html(404, _not_found_page())
                return
            config = {
                "mode": "edit",
                "noteId": int(article["id"]),
                "title": article["title"],
                "content": article["note_content"] or "",
                "categoryId": int(article["category_id"]) if article["category_id"] is not None else None,
                "tags": article["tags"],
                "categories": categories,
                "cancelUrl": f"/article/{note_id}",
            }
            page_title = f"Редактирование: {article['title']}"

        config_json = json.dumps(config, ensure_ascii=False).replace("</", "<\\/")
        theme = user_settings.current_theme()
        html_text = f"""<!doctype html>
<html lang="ru" data-theme="{esc(theme)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(page_title)} — База знаний</title>
<link rel="stylesheet" href="/static/umo/note-editor.css">
<style>
html[data-theme="dark"]{{--note-bg:#0d1218;--note-surface:#151d27;--note-text:#e7eef7;--note-muted:#93a2b6;--note-border:#293545;--note-accent:#6d99ff;--note-accent-hover:#8db3ff;--note-danger:#ff7c7c;color-scheme:dark}}
html[data-theme="dark"] .note-btn{{background:#111923;border-color:#3c4c62;color:var(--note-text)}}
html[data-theme="dark"] .note-btn:hover{{background:#1d2837;border-color:#52647e}}
html[data-theme="dark"] .note-btn-primary{{background:var(--note-accent);border-color:var(--note-accent);color:#081120}}
html[data-theme="dark"] .note-btn-primary:hover{{background:var(--note-accent-hover);border-color:var(--note-accent-hover);color:#081120}}
html[data-theme="dark"] .note-title-input{{background:#0f1722;color:var(--note-text)}}
html[data-theme="dark"] .note-title-input:focus{{background:#0c131c}}
html[data-theme="dark"] .note-field select,
html[data-theme="dark"] .note-field input{{background:#0f1722;border-color:var(--note-border);color:var(--note-text)}}
html[data-theme="dark"] .note-editor-wrap{{background:#0f1722}}
</style>
</head>
<body>
<div id="note-editor-app"></div>
<script id="note-editor-config" type="application/json">{config_json}</script>
<script type="module" src="/static/umo/note-editor.js"></script>
</body>
</html>"""
        self._html(200, html_text)

    def _page_article(self, conn, query, article_id: int) -> None:
        article = store.get_article(conn, article_id)
        if not article:
            self._html(404, _not_found_page())
            return
        msg = qget(query, "msg") or None
        err = qget(query, "err") or None
        categories = store.list_categories(conn)
        all_articles = store.list_articles(conn)
        all_links = store.list_links(conn, article_id)
        file_links = [link for link in all_links if link["kind"] == "file"]
        links = [link for link in all_links if link["kind"] != "file"]

        cat_options = _category_select_options(categories, article["category_id"])
        category_path = category_display_name(
            article["category_name"], article["parent_category_name"]
        )

        title_attr = esc(article["title"])
        is_pdf = article["format"] == "pdf"
        is_image = article["format"] == "image"
        is_note = article["format"] == "note"
        source_url = article["source_url"]
        site = article["site"] or host_of(source_url) or "локальный файл"
        if is_pdf:
            pages = int(article["page_count"] or 0)
            source_html = '<span class="badge badge-pdf">PDF</span>'
            if pages:
                source_html += f"<span>Страниц: {pages}</span>"
            viewer_label = "PDF-документ"
            viewer_note = (
                f"встроенный просмотр · {pages} стр." if pages else "встроенный просмотр"
            )
            viewer_note_title = "PDF открывается встроенным просмотрщиком"
            iframe_attrs = (
                f'src="/view/{article_id}" title="{title_attr}" referrerpolicy="no-referrer"'
            )
        elif is_image:
            img_label = image_kind_label(article["stored_name"])
            img_width = int(article["image_width"] or 0)
            img_height = int(article["image_height"] or 0)
            dims = f"{img_width} × {img_height}" if img_width and img_height else ""
            source_html = f'<span class="badge badge-image">{img_label}</span>'
            if dims:
                source_html += f"<span>{dims}</span>"
            viewer_label = "Изображение"
            viewer_note = f"{img_label} · {dims}" if dims else img_label
            viewer_note_title = "Изображение открывается встроенным просмотрщиком"
            iframe_attrs = (
                f'src="/view/{article_id}" title="{title_attr}" referrerpolicy="no-referrer"'
            )
        elif is_note:
            source_html = '<span class="badge badge-note">Заметка</span>'
            viewer_label = "Заметка"
            viewer_note = "собственный текст"
            viewer_note_title = "Заметка отображается в защищённой области"
            iframe_attrs = (
                f'src="/view/{article_id}" title="{title_attr}" '
                f'sandbox="allow-popups allow-popups-to-escape-sandbox" '
                f'referrerpolicy="no-referrer"'
            )
        else:
            if source_url:
                source_html = (
                    f'<a class="source-link" href="{esc(source_url)}" target="_blank" '
                    f'rel="noopener noreferrer" title="{esc(source_url)}">{esc(site)} ↗</a>'
                )
            else:
                source_html = f'<span class="source-link plain">{esc(site)}</span>'
            viewer_label = "Сохранённая страница"
            viewer_note = "скрипты отключены"
            viewer_note_title = (
                "Скрипты внутри сохранённой страницы отключены для безопасности"
            )
            iframe_attrs = (
                f'src="/view/{article_id}" title="{title_attr}" '
                f'sandbox="allow-popups allow-popups-to-escape-sandbox" '
                f'referrerpolicy="no-referrer"'
            )

        # Список ссылок и материалов
        if links:
            link_rows: list[str] = []
            for link in links:
                kind = link["kind"]
                if kind == "article":
                    badge = '<span class="badge badge-article">Статья</span>'
                    target_id = link["target_article_id"]
                    label = link["target_title"] or link["title"] or "Статья"
                    body = f'<a href="/article/{target_id}">{esc(label)}</a>'
                    sub = ""
                elif kind == "video":
                    badge = '<span class="badge badge-video">Видео</span>'
                    body = (
                        f'<a href="{esc(link["url"])}" target="_blank" rel="noopener noreferrer">'
                        f'{esc(link["title"])} ↗</a>'
                    )
                    sub = f'<span class="link-sub">{esc(host_of(link["url"]))}</span>'
                elif kind == "file":
                    badge = '<span class="badge badge-file">Файл</span>'
                    body = (
                        f'<a href="/file/{link["file_id"]}">'
                        f'{esc(link["title"] or link["file_name"] or "Файл")}</a>'
                    )
                    file_name = link["file_name"] or ""
                    size = human_size(link["file_size"] or 0)
                    sub = f'<span class="link-sub">{esc(file_name)} · {size}</span>'
                else:
                    badge = '<span class="badge badge-web">Ссылка</span>'
                    body = (
                        f'<a href="{esc(link["url"])}" target="_blank" rel="noopener noreferrer">'
                        f'{esc(link["title"])} ↗</a>'
                    )
                    sub = f'<span class="link-sub">{esc(host_of(link["url"]))}</span>'

                link_rows.append(f"""
<div class="link-item">
  <div class="link-main">{badge}<div class="link-text">{body}{sub}</div></div>
  <form method="post" action="/article/{article_id}/links/{link["id"]}/delete" data-confirm="Удалить эту ссылку?">
    <button class="icon-btn" type="submit" title="Удалить ссылку" aria-label="Удалить ссылку">✕</button>
  </form>
</div>""")
            links_html = '<div class="links-list">' + "\n".join(link_rows) + "</div>"
        else:
            links_html = (
                '<p class="muted links-empty">Пока ничего не добавлено. '
                "Сошлитесь на другую статью, добавьте видео или внешнюю ссылку.</p>"
            )

        # Прикреплённые файлы выносятся в отдельный блок сверху страницы.
        attachment_items: list[str] = []
        for link in file_links:
            att_title = link["title"] or link["file_name"] or "Файл"
            file_name = link["file_name"] or ""
            size = human_size(link["file_size"] or 0)
            sub = size if not file_name or file_name == att_title else f"{file_name} · {size}"
            attachment_items.append(
                f"""
<div class="attachment-item">
  <a class="attachment-link" href="/file/{link["file_id"]}" download title="Скачать «{esc(att_title)}»">
    <span class="attachment-icon">📄</span>
    <span class="attachment-info">
      <span class="attachment-name">{esc(att_title)}</span>
      <span class="attachment-sub">{esc(sub)}</span>
    </span>
    <span class="attachment-dl">Скачать ↓</span>
  </a>
  <form method="post" action="/article/{article_id}/links/{link["id"]}/delete" data-confirm="Удалить прикреплённый файл «{esc(att_title)}»?">
    <button class="icon-btn" type="submit" title="Удалить файл" aria-label="Удалить прикреплённый файл">✕</button>
  </form>
</div>"""
            )
        if attachment_items:
            attachments_html = '<div class="attachments-list">' + "\n".join(attachment_items) + "</div>"
        else:
            attachments_html = (
                '<p class="attachments-empty">Файлы пока не прикреплены. '
                "Нажмите «Прикрепить файл», чтобы добавить.</p>"
            )

        target_options = ['<option value="">— выберите статью —</option>']
        for other in all_articles:
            if other["id"] == article_id:
                continue
            target_options.append(
                f'<option value="{other["id"]}">{esc(other["title"])} · {esc(other["site"] or "файл")}</option>'
            )

        section_href = (
            f"/?category={article['category_id']}"
            if article["category_id"] is not None
            else "/?category=none"
        )
        content = f"""
<nav class="article-nav" aria-label="Навигация по статье">
  <a class="btn btn-sm" href="/">← На главную</a>
  <a class="btn btn-sm article-nav-section" href="{section_href}" title="Открыть раздел «{esc(category_path)}»">В раздел</a>
  <span class="article-nav-path">{esc(category_path)}</span>
</nav>

<section class="article-head">
  <div class="article-title-row">
    <h1>{esc(article["title"])}</h1>
    <button type="button" class="icon-btn js-title-edit" data-id="{article["id"]}"
            data-title="{title_attr}" title="Переименовать статью" aria-label="Переименовать статью">✎</button>
  </div>
  <div class="meta-row">
    {source_html}
    <span>Сохранено: {esc(fmt_date(article["saved_at"]))}</span>
    <span>Размер: {human_size(article["file_size"])}</span>
    <span>#{article["id"]}</span>
  </div>
  <div class="article-controls">
    <form method="post" action="/article/{article_id}/category" class="ctl">
      <label for="article-cat">Раздел</label>
      <select id="article-cat" name="category_id" class="js-quick-cat" data-id="{article_id}" aria-label="Раздел статьи">
        {cat_options}
      </select>
      <noscript><button class="btn btn-sm" type="submit">OK</button></noscript>
    </form>
    <form method="post" action="/article/{article_id}/tags" class="ctl ctl-tags">
      <label for="article-tags">Теги <span class="muted">через запятую</span></label>
      <input id="article-tags" type="text" name="tags" value="{esc(article["tags"])}" placeholder="например: linux, сети, howto">
      <button class="btn btn-sm" type="submit">Сохранить</button>
    </form>
  </div>
</section>

<section class="attachments-panel" id="attachments" aria-label="Прикреплённые файлы">
  <div class="attachments-head">
    <h2>Прикреплённые файлы <span class="count">{len(file_links)}</span></h2>
    <label class="btn btn-primary btn-sm attachment-add" id="attachment-add-label" for="attachment-file-input">📎 Прикрепить файл
      <input type="file" id="attachment-file-input" data-article-id="{article_id}" multiple hidden>
    </label>
  </div>
  {attachments_html}
  <div id="attachment-status" class="attachment-status" role="status" hidden></div>
</section>

<section class="viewer-wrap" aria-label="Содержимое статьи">
  <div class="viewer-bar">
    <span class="viewer-label">{viewer_label}</span>
    <span class="viewer-note" title="{esc(viewer_note_title)}">{esc(viewer_note)}</span>
    <div class="viewer-actions">
      {f'<a class="btn btn-primary viewer-open" href="/note/{article_id}/edit">✎ Редактировать</a>' if is_note else ''}
      <button type="button" class="btn btn-danger-ghost viewer-delete js-article-delete"
              data-id="{article_id}" data-title="{title_attr}"
              title="Удалить из базы знаний">Удалить из базы</button>
      <a class="btn viewer-download" href="/download/{article_id}" download title="Скачать статью">Скачать ↓</a>
      <a class="btn viewer-open" href="/open/{article_id}" target="_blank" rel="noopener noreferrer">Открыть в новой вкладке ↗</a>
    </div>
  </div>
  <iframe class="viewer-frame" {iframe_attrs}></iframe>
</section>

<section class="panel" id="links">
  <div class="panel-head">
    <h2>Ссылки и материалы</h2>
    <span class="muted">связанные статьи, видео и внешние ссылки</span>
  </div>
  {links_html}

  <form method="post" action="/article/{article_id}/links" class="link-form" id="link-form">
    <div class="lf-row">
      <label class="lf lf-kind">Тип
        <select name="kind" id="link-kind">
          <option value="article">Другая статья</option>
          <option value="video">Видео</option>
          <option value="web">Внешняя ссылка</option>
        </select>
      </label>
      <label class="lf lf-article">Статья
        <select name="target_article_id">
          {"".join(target_options)}
        </select>
      </label>
      <label class="lf lf-url" hidden>Ссылка
        <input type="text" name="url" inputmode="url" placeholder="https://youtube.com/watch?v=…">
      </label>
      <label class="lf lf-title">Название <span class="muted">(необязательно)</span>
        <input type="text" name="title" maxlength="300" placeholder="Подпись ссылки">
      </label>
      <button class="btn btn-primary" type="submit" id="link-submit">Добавить</button>
    </div>
    <p class="hint">Видео и внешние ссылки открываются в новой вкладке. Файлы прикрепляются в блоке «Прикреплённые файлы» выше.</p>
  </form>
</section>

<div class="danger-zone">
  <form method="post" action="/article/{article_id}/delete"
        data-confirm="Удалить статью «{title_attr}» из базы? Копия HTML и вложения будут удалены. Исходный файл, из которого она импортирована, не затрагивается.">
    <button class="btn btn-danger-ghost" type="submit">Удалить статью из базы</button>
  </form>
</div>
"""
        self._html(
            200,
            render_page(
                article["title"],
                content,
                query="",
                msg=msg,
                err=err,
                wide=(article["format"] == "html"),
            ),
        )

    def _export_archive(self, conn) -> None:
        if not self.server.archive_lock.acquire(blocking=False):
            self._error_page(
                409,
                "Идёт другая операция",
                "Дождитесь завершения экспорта или импорта архива.",
            )
            return
        fd, tmp_name = tempfile.mkstemp(prefix="kb-export-", suffix=".zip")
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            result = archive.export_archive(conn, self.server.data_dir, tmp_path)
            size = int(result["size"])
            filename = f"kb-archive-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                with open(tmp_path, "rb") as source:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
        finally:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            self.server.archive_lock.release()

    def _serve_open_page(self, conn, article_id: int) -> None:
        article = store.get_article(conn, article_id)
        if not article:
            self._html(404, _not_found_page())
            return
        file_links = [
            link for link in store.list_links(conn, article_id) if link["kind"] == "file"
        ]
        file_items: list[str] = []
        for link in file_links:
            title = link["title"] or link["file_name"] or "Файл"
            size = human_size(link["file_size"] or 0)
            file_items.append(
                f'<a class="open-file" href="/file/{link["file_id"]}" download '
                f'title="Скачать «{esc(title)}»">'
                f'<span class="open-file-icon">📄</span>'
                f'<span class="open-file-name">{esc(title)}</span>'
                f'<span class="open-file-size">{esc(size)}</span>'
                f'<span class="open-file-dl">↓</span></a>'
            )
        if file_items:
            files_html = '<div class="open-files-list" id="open-files-list">' + "".join(file_items) + "</div>"
        else:
            files_html = (
                '<div class="open-files-list" id="open-files-list">'
                '<span class="open-files-empty">нет прикреплённых файлов</span></div>'
            )
        title_text = article["title"]
        theme = user_settings.load_settings()["theme"]
        category_id = article["category_id"]
        section_href = f"/?category={category_id}" if category_id is not None else "/?category=none"
        section_name = category_display_name(
            article["category_name"], article["parent_category_name"]
        )
        section_title = (
            f"Открыть раздел «{esc(section_name)}»" if category_id is not None
            else "Открыть раздел «Без раздела»"
        )
        html_text = f"""<!doctype html>
<html lang="ru" data-theme="{esc(theme)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title_text)} — База знаний</title>
<style>
*{{box-sizing:border-box}}
html,body{{margin:0;padding:0}}
body{{min-height:100vh;background:#eef1f6;color:#1b2430;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans",Ubuntu,Cantarell,"DejaVu Sans",Arial,sans-serif;font-size:13.5px}}
html[data-theme="dark"]{{color-scheme:dark}}
html[data-theme="dark"] body{{background:#0d1218;color:#e7eef7}}
html[data-theme="dark"] .open-header{{background:#151d27;border-bottom-color:#293545;box-shadow:none}}
html[data-theme="dark"] .open-title{{color:#e7eef7}}
html[data-theme="dark"] .open-nav-link{{background:#111923;border-color:#293545;color:#a7b4c6}}
html[data-theme="dark"] .open-nav-link:hover{{background:#1a2b49;border-color:#35518a;color:#cfe0ff}}
html[data-theme="dark"] .open-files{{color:#93a2b6}}
html[data-theme="dark"] .open-files-label{{color:#c2cede}}
html[data-theme="dark"] .open-file{{background:#172238;border-color:#2d4164;color:#a9c7ff}}
html[data-theme="dark"] .open-file:hover{{background:#223a63;border-color:#6d99ff;color:#d2e2ff}}
html[data-theme="dark"] .open-file-size{{color:#93a2b6}}
html[data-theme="dark"] .open-file-dl{{color:#8db3ff}}
html[data-theme="dark"] .open-add-file,
html[data-theme="dark"] .open-download{{background:#1a2b49;border-color:#35518a;color:#a9c7ff}}
html[data-theme="dark"] .open-add-file:hover,
html[data-theme="dark"] .open-download:hover{{background:#223a63;border-color:#6d99ff;color:#d2e2ff}}
html[data-theme="dark"] .open-frame{{background:#0d1218}}
html[data-theme="dark"] .open-upload-status{{color:#93a2b6}}
.open-header{{display:flex;flex-direction:column;gap:7px;padding:8px 14px 9px;border-bottom:1px solid #e1e6ed;background:#fff;box-shadow:0 1px 3px rgba(20,30,50,.04)}}
.open-top{{display:flex;align-items:center;gap:10px;min-width:0}}
.open-nav{{display:flex;align-items:center;flex-wrap:wrap;gap:6px;flex:none}}
.open-nav-link{{flex:none;display:inline-flex;align-items:center;padding:4px 9px;border:1px solid #e1e6ed;border-radius:999px;background:#f8fafc;color:#4b5563;font-size:12.5px;font-weight:550;line-height:1.35;text-decoration:none;white-space:nowrap;transition:background .15s,border-color .15s,color .15s}}
.open-nav-link:hover{{border-color:#b9cdf3;background:#eef4ff;color:#235bcc}}
.open-title{{flex:1;min-width:0;margin:0;overflow:hidden;font-size:16px;font-weight:650;text-overflow:ellipsis;white-space:nowrap}}
.open-download{{flex:none;display:inline-flex;align-items:center;gap:5px;padding:4px 10px;border:1px solid #b9cdf3;border-radius:999px;background:#eaf1ff;color:#235bcc;font-size:12.5px;font-weight:600;text-decoration:none;white-space:nowrap;transition:background .15s,border-color .15s}}
.open-download:hover{{border-color:#2f6fed;background:#dfeaff;color:#1b49a8}}
.open-files{{display:flex;align-items:center;flex-wrap:wrap;gap:6px 8px;color:#687382;font-size:12.5px}}
.open-files-label{{color:#4b5563;font-weight:600;white-space:nowrap}}
.open-files-list{{display:flex;flex-wrap:wrap;gap:6px;min-width:0}}
.open-file{{display:inline-flex;align-items:center;gap:6px;max-width:340px;padding:4px 10px 4px 8px;border:1px solid #d5e0f2;border-radius:999px;background:#f6f9ff;color:#235bcc;text-decoration:none;transition:background .15s,border-color .15s}}
.open-file:hover{{border-color:#9bb8ee;background:#e8f0ff;color:#1b49a8}}
.open-file-icon{{flex:none}}
.open-file-name{{overflow:hidden;font-weight:550;text-overflow:ellipsis;white-space:nowrap}}
.open-file-size{{color:#687382;font-size:11.5px;white-space:nowrap}}
.open-file-dl{{color:#2f6fed;font-weight:700}}
.open-files-empty{{color:#8a95a3}}
.open-add-file{{display:inline-flex;align-items:center;gap:5px;padding:4px 10px;border:1px solid #b9cdf3;border-radius:999px;background:#eaf1ff;color:#235bcc;font-size:12.5px;font-weight:600;white-space:nowrap;cursor:pointer;transition:background .15s,border-color .15s}}
.open-add-file:hover{{border-color:#2f6fed;background:#dfeaff}}
.open-add-file.is-loading{{opacity:.55;pointer-events:none}}
.open-upload-status{{font-size:12px;color:#687382}}
.open-upload-status.is-error{{color:#cc3d3d}}
.open-upload-status.is-ok{{color:#237a46}}
.open-frame{{display:block;width:100%;height:100vh;min-height:0;border:0;background:#fff}}
@media (max-width:700px){{.open-top{{flex-wrap:wrap}}.open-nav{{order:1;flex:0 1 auto;min-width:0}}.open-download{{order:2;margin-left:auto}}.open-title{{order:3;flex-basis:100%;font-size:15px}}}}
@media (max-width:600px){{.open-header{{padding:7px 10px 8px}}.open-file{{max-width:100%}}}}
</style>
</head>
<body class="open-body">
<header class="open-header" id="open-header">
  <div class="open-top">
    <nav class="open-nav" aria-label="Навигация">
      <a class="open-nav-link open-back" href="/article/{article_id}">← К статье</a>
      <a class="open-nav-link" href="/">На главную</a>
      <a class="open-nav-link open-section-link" href="{section_href}" title="{section_title}">В раздел</a>
    </nav>
    <h1 class="open-title">{esc(title_text)}</h1>
    <a class="open-download" href="/download/{article_id}" download title="Скачать статью">⬇ Скачать</a>
  </div>
  <div class="open-files">
    <span class="open-files-label">Прикреплённые файлы:</span>
    {files_html}
    <label class="open-add-file" id="open-add-file-label" for="open-file-input">📎 Добавить файл
      <input type="file" id="open-file-input" data-article-id="{article_id}" multiple hidden>
    </label>
    <span class="open-upload-status" id="open-upload-status" role="status" aria-live="polite"></span>
  </div>
</header>
<iframe class="open-frame" id="open-frame" src="/view/{article_id}?open=1" title="{esc(title_text)}"></iframe>
<script src="/static/open_header.js" defer></script>
</body>
</html>"""
        self._html(200, html_text)

    def _serve_article_html(self, conn, article_id: int, embed: bool, open_embed: bool = False) -> None:
        row = conn.execute(
            """SELECT stored_name, title, format, page_count, original_name,
                      image_width, image_height
               FROM articles WHERE id = ?""",
            (article_id,),
        ).fetchone()
        if not row:
            self._html(404, _not_found_page())
            return
        path = self.server.data_dir / "articles" / row["stored_name"]

        if row["format"] == "image":
            if embed:
                body = render_image_viewer(
                    article_id,
                    row["title"],
                    int(row["image_width"] or 0),
                    int(row["image_height"] or 0),
                    row["stored_name"],
                )
                self._html(200, body)
                return
            try:
                raw = path.read_bytes()
            except OSError:
                self._html(404, _not_found_page())
                return
            is_png = str(row["stored_name"]).lower().endswith(".png")
            filename = row["original_name"] or ("image.png" if is_png else "image.jpg")
            self._send(
                200,
                raw,
                "image/png" if is_png else "image/jpeg",
                {
                    "Content-Disposition": "inline; filename*=UTF-8''" + quote(filename),
                    "Cache-Control": "no-store",
                },
            )
            return

        if row["format"] == "pdf":
            if embed:
                body = render_pdf_viewer(
                    article_id, row["title"], int(row["page_count"] or 0)
                )
                self._html(200, body)
                return
            try:
                raw = path.read_bytes()
            except OSError:
                self._html(404, _not_found_page())
                return
            filename = row["original_name"] or "document.pdf"
            self._send(
                200,
                raw,
                "application/pdf",
                {
                    "Content-Disposition": "inline; filename*=UTF-8''" + quote(filename),
                    "Cache-Control": "no-store",
                },
            )
            return

        try:
            raw = path.read_bytes()
        except OSError:
            self._html(404, _not_found_page())
            return
        text = decode_html(raw)
        if embed:
            text = inject_base_target(text)
        csp = "sandbox allow-popups allow-popups-to-escape-sandbox"
        if open_embed:
            # Странице /open/<id> нужен доступ к документу внутри iframe, чтобы
            # синхронизировать прокрутку; скрипты в самом документе остаются запрещены.
            csp = "sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox"
        self._send(
            200,
            text.encode("utf-8"),
            "text/html; charset=utf-8",
            {
                "Content-Security-Policy": csp,
                "Cache-Control": "no-store",
            },
        )

    def _serve_article_download(self, conn, article_id: int) -> None:
        row = conn.execute(
            """SELECT stored_name, title, format, original_name
               FROM articles WHERE id = ?""",
            (article_id,),
        ).fetchone()
        if not row:
            self._html(404, _not_found_page())
            return
        path = self.server.data_dir / "articles" / row["stored_name"]
        try:
            body = path.read_bytes()
        except OSError:
            self._html(404, _not_found_page())
            return
        fmt = row["format"]
        ext = Path(row["stored_name"]).suffix.lower()
        if fmt == "pdf":
            mime = "application/pdf"
            default_ext = ".pdf"
        elif fmt == "image":
            is_png = ext == ".png"
            mime = "image/png" if is_png else "image/jpeg"
            default_ext = ".png" if is_png else ".jpg"
        else:
            mime = "text/html; charset=utf-8"
            default_ext = ".html"
        name = store.safe_filename(row["original_name"] or row["title"] or "article")
        if not Path(name).suffix:
            name += default_ext
        disposition = "attachment; filename*=UTF-8''" + quote(name)
        self._send(
            200,
            body,
            mime,
            {
                "Content-Disposition": disposition,
                "Cache-Control": "no-store",
            },
        )

    def _serve_file(self, conn, file_id: int) -> None:
        row = store.get_file(conn, file_id)
        if not row:
            self._html(404, _not_found_page())
            return
        path = self.server.data_dir / "files" / row["stored_name"]
        try:
            body = path.read_bytes()
        except OSError:
            self._html(404, _not_found_page())
            return
        disposition = "attachment; filename*=UTF-8''" + quote(row["original_name"])
        self._send(
            200,
            body,
            row["mime"] or "application/octet-stream",
            {
                "Content-Disposition": disposition,
                "Cache-Control": "no-store",
            },
        )

    # ------------------------------------------------------------------
    # POST
    # ------------------------------------------------------------------

    def do_POST(self) -> None:
        conn = store.connect(self.server.db_path)
        try:
            self._handle_post(conn)
        except PayloadTooLarge:
            self.close_connection = True
            self._send(
                413,
                b"Payload too large",
                "text/plain; charset=utf-8",
                {"Connection": "close"},
            )
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            try:
                self._json(500, {"ok": False, "error": "Внутренняя ошибка сервера"})
            except Exception:
                pass
        finally:
            conn.close()

    def _handle_post(self, conn) -> None:
        path = urlsplit(self.path).path
        try:
            if path == "/settings/appearance":
                self._post_settings_appearance(conn)
                return
            if path == "/settings/server":
                self._post_settings_server(conn)
                return
            if path == "/settings/data-dir":
                self._post_settings_data_dir(conn)
                return
            if path == "/sections":
                self._post_create_section(conn)
                return
            m = re.fullmatch(r"/sections/(\d+)/subsections", path)
            if m:
                self._post_create_subsection(conn, int(m.group(1)))
                return
            if path == "/categories":
                self._post_create_category(conn)
                return
            m = re.fullmatch(r"/categories/(\d+)/rename", path)
            if m:
                self._post_rename_category(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/categories/(\d+)/delete", path)
            if m:
                self._post_delete_category(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/article/(\d+)/category", path)
            if m:
                self._post_article_category(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/article/(\d+)/tags", path)
            if m:
                self._post_article_tags(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/article/(\d+)/title", path)
            if m:
                self._post_article_title(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/article/(\d+)/links", path)
            if m:
                self._post_add_link(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/article/(\d+)/links/(\d+)/delete", path)
            if m:
                self._post_delete_link(conn, int(m.group(1)), int(m.group(2)))
                return
            m = re.fullmatch(r"/article/(\d+)/delete", path)
            if m:
                self._post_delete_article(conn, int(m.group(1)))
                return

            # JSON/raw API
            if path == "/api/archive/export/start":
                self._api_archive_export_start()
                return
            if path == "/api/archive/import/start":
                self._api_archive_import_start(conn)
                return
            if path == "/api/archive/import":
                self._api_archive_import(conn)
                return
            if path in ("/api/import", "/api/import-html"):
                self._api_import(conn)
                return
            if path == "/api/notes":
                self._api_note_create(conn)
                return
            m = re.fullmatch(r"/api/note/(\d+)", path)
            if m:
                self._api_note_update(conn, int(m.group(1)))
                return
            if path == "/api/categories":
                self._api_create_category(conn)
                return
            m = re.fullmatch(r"/api/categories/(\d+)", path)
            if m:
                self._api_rename_category(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/api/categories/(\d+)/delete", path)
            if m:
                self._api_delete_category(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/api/article/(\d+)/category", path)
            if m:
                self._api_article_category(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/api/article/(\d+)/title", path)
            if m:
                self._api_article_title(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/api/article/(\d+)/delete", path)
            if m:
                self._api_article_delete(conn, int(m.group(1)))
                return
            m = re.fullmatch(r"/api/article/(\d+)/file-link", path)
            if m:
                self._api_file_link(conn, int(m.group(1)))
                return

            if path.startswith("/api/"):
                self._json(404, {"ok": False, "error": "Не найдено"})
            else:
                self._html(404, _not_found_page())
        except ValueError as exc:
            if path.startswith("/api/"):
                self._json(400, {"ok": False, "error": str(exc)})
            else:
                self._redirect_msg("/", err=str(exc))

    # --- формы (обычные POST с редиректом) ---

    def _post_create_section(self, conn) -> None:
        form = self._form()
        try:
            store.create_category(conn, form.get("name", ""))
            self._redirect_msg("/sections", msg="Раздел создан")
        except ValueError as exc:
            self._redirect_msg("/sections", err=str(exc))

    def _post_create_subsection(self, conn, parent_id: int) -> None:
        form = self._form()
        try:
            store.create_category(conn, form.get("name", ""), parent_id=parent_id)
            self._redirect_msg("/sections", msg="Подраздел создан")
        except ValueError as exc:
            self._redirect_msg("/sections", err=str(exc))

    def _post_create_category(self, conn) -> None:
        form = self._form()
        try:
            store.create_category(conn, form.get("name", ""))
            self._redirect_msg("/", msg="Раздел создан")
        except ValueError as exc:
            self._redirect_msg("/", err=str(exc))

    def _post_rename_category(self, conn, category_id: int) -> None:
        form = self._form()
        try:
            ok = store.rename_category(conn, category_id, form.get("name", ""))
            self._redirect_msg("/", msg="Раздел переименован" if ok else None, err=None if ok else "Раздел не найден")
        except ValueError as exc:
            self._redirect_msg("/", err=str(exc))

    def _post_delete_category(self, conn, category_id: int) -> None:
        self._form()
        ok = store.delete_category(conn, category_id)
        self._redirect_msg(
            "/",
            msg="Раздел удалён, его статьи перенесены в «Без раздела»" if ok else None,
            err=None if ok else "Раздел не найден",
        )

    def _parse_article_and_category(self, form: dict[str, str]) -> tuple[int | None]:
        raw = (form.get("category_id") or "").strip()
        if not raw or raw == "0":
            return (None,)
        if not raw.isdigit():
            raise ValueError("Некорректный раздел")
        return (int(raw),)

    def _post_article_category(self, conn, article_id: int) -> None:
        form = self._form()
        try:
            (category_id,) = self._parse_article_and_category(form)
            ok = store.assign_category(conn, article_id, category_id)
            if not ok:
                raise ValueError("Статья не найдена")
            self._redirect_msg(f"/article/{article_id}", msg="Раздел обновлён")
        except ValueError as exc:
            self._redirect_msg(f"/article/{article_id}", err=str(exc))

    def _post_article_tags(self, conn, article_id: int) -> None:
        form = self._form()
        ok = store.update_tags(conn, article_id, form.get("tags", ""))
        if not ok:
            self._redirect_msg("/", err="Статья не найдена")
            return
        self._redirect_msg(f"/article/{article_id}", msg="Теги сохранены")

    def _post_article_title(self, conn, article_id: int) -> None:
        form = self._form()
        try:
            ok = store.update_title(conn, article_id, form.get("title", ""))
            if not ok:
                raise ValueError("Статья не найдена")
            self._redirect_msg(f"/article/{article_id}", msg="Название обновлено")
        except ValueError as exc:
            self._redirect_msg(f"/article/{article_id}", err=str(exc))

    def _post_add_link(self, conn, article_id: int) -> None:
        form = self._form()
        if not store.get_article(conn, article_id):
            self._redirect_msg("/", err="Статья не найдена")
            return
        kind = (form.get("kind") or "").strip()
        title = (form.get("title") or "").strip()
        try:
            if kind == "article":
                raw_target = (form.get("target_article_id") or "").strip()
                if not raw_target.isdigit():
                    raise ValueError("Выберите статью из списка")
                store.add_link_article(conn, article_id, int(raw_target), title)
            elif kind in ("video", "web"):
                store.add_link_url(conn, article_id, kind, title, form.get("url", ""))
            elif kind == "file":
                raise ValueError("Для загрузки файла нужен JavaScript в браузере")
            else:
                raise ValueError("Неизвестный тип ссылки")
            self._redirect_msg(f"/article/{article_id}", msg="Ссылка добавлена", anchor="links")
        except ValueError as exc:
            self._redirect_msg(f"/article/{article_id}", err=str(exc), anchor="links")

    def _post_delete_link(self, conn, article_id: int, link_id: int) -> None:
        self._form()
        row = conn.execute(
            "SELECT kind FROM links WHERE id = ? AND article_id = ?",
            (link_id, article_id),
        ).fetchone()
        is_file = row is not None and row["kind"] == "file"
        ok = store.delete_link(conn, self.server.data_dir, link_id, article_id=article_id)
        self._redirect_msg(
            f"/article/{article_id}",
            msg=("Файл удалён" if is_file else "Ссылка удалена") if ok else None,
            err=None if ok else "Ссылка не найдена",
            anchor="attachments" if is_file else "links",
        )

    def _post_delete_article(self, conn, article_id: int) -> None:
        self._form()
        ok = store.delete_article(conn, self.server.data_dir, article_id)
        self._redirect_msg(
            "/",
            msg="Статья удалена из базы" if ok else None,
            err=None if ok else "Статья не найдена",
        )

    # --- JSON/raw API ---

    @staticmethod
    def _note_payload(data: dict) -> tuple[str, str, str, int | None, str]:
        raw_category = data.get("category_id")
        if raw_category in (None, "", 0, "0"):
            category_id: int | None = None
        else:
            try:
                category_id = int(raw_category)
            except (TypeError, ValueError) as exc:
                raise ValueError("Некорректный раздел") from exc
        title = str(data.get("title", "") or "")
        content_html = str(data.get("content_html", "") or "")
        vanilla_html = str(data.get("vanilla_html", "") or content_html)
        tags = str(data.get("tags", "") or "")
        return title, content_html, vanilla_html, category_id, tags

    def _api_note_create(self, conn) -> None:
        try:
            data = self._json_body(MAX_NOTE_JSON)
            title, content_html, vanilla_html, category_id, tags = self._note_payload(data)
            note_id = store.create_note(
                conn,
                self.server.data_dir,
                title,
                content_html,
                vanilla_html,
                category_id=category_id,
                tags=tags,
            )
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            traceback.print_exc()
            self._json(500, {"ok": False, "error": f"Не удалось сохранить заметку: {exc}"})
            return
        self._json(
            200,
            {
                "ok": True,
                "id": note_id,
                "article_url": f"/article/{note_id}",
                "edit_url": f"/note/{note_id}/edit",
            },
        )

    def _api_note_update(self, conn, note_id: int) -> None:
        try:
            data = self._json_body(MAX_NOTE_JSON)
            title, content_html, vanilla_html, category_id, tags = self._note_payload(data)
            article = store.get_article(conn, note_id)
            if not article or article["format"] != "note":
                self._json(404, {"ok": False, "error": "Заметка не найдена"})
                return
            updated_id = store.update_note(
                conn,
                self.server.data_dir,
                note_id,
                title,
                content_html,
                vanilla_html,
                category_id=category_id,
                tags=tags,
            )
        except LookupError as exc:
            self._json(404, {"ok": False, "error": str(exc)})
            return
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            traceback.print_exc()
            self._json(500, {"ok": False, "error": f"Не удалось сохранить заметку: {exc}"})
            return
        self._json(
            200,
            {
                "ok": True,
                "id": updated_id,
                "article_url": f"/article/{updated_id}",
                "edit_url": f"/note/{updated_id}/edit",
            },
        )

    def _api_create_category(self, conn) -> None:
        data = self._json_body()
        raw_parent = data.get("parent_id")
        parent_id: int | None = None
        if raw_parent not in (None, ""):
            try:
                parent_id = int(raw_parent)
            except (TypeError, ValueError):
                self._json(400, {"ok": False, "error": "Некорректный родительский раздел"})
                return
        try:
            category_id = store.create_category(
                conn, str(data.get("name", "")), parent_id=parent_id
            )
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        self._json(200, {"ok": True, "id": category_id})

    def _api_rename_category(self, conn, category_id: int) -> None:
        data = self._json_body()
        try:
            ok = store.rename_category(conn, category_id, str(data.get("name", "")))
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        if not ok:
            self._json(404, {"ok": False, "error": "Раздел не найден"})
            return
        self._json(200, {"ok": True})

    def _api_delete_category(self, conn, category_id: int) -> None:
        self._read_body(MAX_JSON)
        ok = store.delete_category(conn, category_id)
        if not ok:
            self._json(404, {"ok": False, "error": "Раздел не найден"})
            return
        self._json(200, {"ok": True})

    def _api_article_category(self, conn, article_id: int) -> None:
        data = self._json_body()
        raw = data.get("category_id")
        if raw is None or raw == "" or raw == 0:
            category_id = None
        else:
            try:
                category_id = int(raw)
            except (TypeError, ValueError):
                self._json(400, {"ok": False, "error": "Некорректный раздел"})
                return
        try:
            ok = store.assign_category(conn, article_id, category_id)
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        if not ok:
            self._json(404, {"ok": False, "error": "Статья не найдена"})
            return
        self._json(200, {"ok": True})

    def _api_article_title(self, conn, article_id: int) -> None:
        data = self._json_body()
        try:
            ok = store.update_title(conn, article_id, str(data.get("title", "")))
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        if not ok:
            self._json(404, {"ok": False, "error": "Статья не найдена"})
            return
        self._json(200, {"ok": True})

    def _api_article_delete(self, conn, article_id: int) -> None:
        self._read_body(MAX_JSON)
        ok = store.delete_article(conn, self.server.data_dir, article_id)
        if not ok:
            self._json(404, {"ok": False, "error": "Материал не найден"})
            return
        self._json(200, {"ok": True})

    def _api_article_attachments(self, conn, article_id: int) -> None:
        article = store.get_article(conn, article_id)
        if not article:
            self._json(404, {"ok": False, "error": "Статья не найдена"})
            return
        files = []
        for link in store.list_links(conn, article_id):
            if link["kind"] != "file":
                continue
            files.append(
                {
                    "id": link["id"],
                    "file_id": link["file_id"],
                    "title": link["title"] or link["file_name"] or "Файл",
                    "file_name": link["file_name"] or "",
                    "size": link["file_size"] or 0,
                    "url": f"/file/{link['file_id']}",
                }
            )
        self._json(
            200,
            {"ok": True, "article_id": article_id, "title": article["title"], "files": files},
        )

    def _api_file_link(self, conn, article_id: int) -> None:
        if not store.get_article(conn, article_id):
            self._json(404, {"ok": False, "error": "Статья не найдена"})
            return
        data = self._read_body(MAX_FILE_UPLOAD)
        filename = self._header_value("X-Filename", "file")
        title = self._header_value("X-Title", "")
        mime = self.headers.get("Content-Type", "")
        if mime == "application/octet-stream":
            mime = ""
        try:
            link_id = store.add_file_link(
                conn, self.server.data_dir, article_id, title, filename, data, mime
            )
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        self._json(200, {"ok": True, "id": link_id})

    def _api_archive_job_status(self, job_id: str) -> None:
        public = self._public_job(job_id)
        if public is None:
            self._json(404, {"ok": False, "error": "Задача не найдена"})
            return
        self._json(200, public)

    def _api_archive_export_start(self) -> None:
        self._read_body(MAX_JSON)
        if not self.server.archive_lock.acquire(blocking=False):
            self._json(409, {"ok": False, "error": "Другая операция с архивом уже выполняется"})
            return
        job_id: str | None = None
        try:
            fd, tmp_name = tempfile.mkstemp(prefix="kb-export-", suffix=".zip")
            os.close(fd)
            output_path = Path(tmp_name)
            filename = f"kb-archive-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
            job_id = self._create_job("export", filename=filename)
            with self.server.jobs_lock:
                self.server.jobs[job_id]["path"] = output_path
            threading.Thread(
                target=self._run_export_job,
                args=(job_id, output_path, filename),
                daemon=True,
            ).start()
        except Exception as exc:
            if job_id is not None:
                self._fail_job(job_id, exc)
            else:
                self.server.archive_lock.release()
            traceback.print_exc()
            self._json(500, {"ok": False, "error": f"Не удалось запустить экспорт: {exc}"})
            return
        self._json(200, {"ok": True, "job_id": job_id})

    def _api_archive_import_start(self, conn) -> None:
        tmp_path: Path | None = None
        lock_acquired = False
        job_id: str | None = None
        try:
            tmp_path = self._read_body_to_temp(MAX_ARCHIVE_UPLOAD, suffix=".zip")
            if not self.server.archive_lock.acquire(blocking=False):
                self._json(409, {"ok": False, "error": "Другая операция с архивом уже выполняется"})
                return
            lock_acquired = True
            # Закрываем соединение с текущей БД перед заменой каталога данных.
            try:
                conn.close()
            except Exception:
                pass
            job_id = self._create_job("import")
            with self.server.jobs_lock:
                self.server.jobs[job_id]["path"] = tmp_path
            threading.Thread(
                target=self._run_import_job,
                args=(job_id, tmp_path),
                daemon=True,
            ).start()
            tmp_path = None  # файл теперь принадлежит фоновой задаче
            lock_acquired = False  # блокировку снимет задача
        except PayloadTooLarge:
            raise
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            if job_id is not None:
                self._fail_job(job_id, exc)
            traceback.print_exc()
            self._json(500, {"ok": False, "error": f"Не удалось запустить импорт: {exc}"})
            return
        finally:
            if lock_acquired:
                self.server.archive_lock.release()
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        self._json(200, {"ok": True, "job_id": job_id})

    def _download_export_job(self, job_id: str) -> None:
        with self.server.jobs_lock:
            job = self.server.jobs.get(job_id)
            job_copy = dict(job) if job is not None else None
        if job_copy is None or job_copy.get("type") != "export":
            self._html(404, _not_found_page())
            return
        if job_copy.get("status") != "done":
            self._error_page(409, "Архив ещё не готов", "Дождитесь завершения экспорта.")
            return
        path = job_copy.get("path")
        if not isinstance(path, Path) or not path.is_file():
            self._html(404, _not_found_page())
            return
        size = path.stat().st_size
        filename = job_copy.get("filename") or "kb-archive.zip"
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            with open(path, "rb") as source:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

    def _api_archive_import(self, conn) -> None:
        tmp_path: Path | None = None
        lock_acquired = False
        try:
            tmp_path = self._read_body_to_temp(MAX_ARCHIVE_UPLOAD, suffix=".zip")
            if not self.server.archive_lock.acquire(blocking=False):
                self._json(409, {"ok": False, "error": "Другая операция с архивом уже выполняется"})
                return
            lock_acquired = True
            # Закрываем соединение с текущей БД перед заменой каталога данных.
            try:
                conn.close()
            except Exception:
                pass
            result = archive.import_archive(self.server.data_dir, tmp_path)
        except PayloadTooLarge:
            raise
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except FileNotFoundError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            traceback.print_exc()
            self._json(500, {"ok": False, "error": f"Не удалось импортировать архив: {exc}"})
            return
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            if lock_acquired:
                self.server.archive_lock.release()
        self._json(200, {"ok": True, **result})

    def _api_import(self, conn) -> None:
        raw = self._read_body(MAX_IMPORT_UPLOAD)
        filename = self._header_value("X-Filename", "upload.html")
        saved_at: str | None = None
        mtime_raw = self.headers.get("X-File-Mtime")
        if mtime_raw:
            try:
                mtime_ms = float(mtime_raw)
                if mtime_ms > 0:
                    saved_at = datetime.fromtimestamp(mtime_ms / 1000.0).isoformat(timespec="seconds")
            except (ValueError, OSError, OverflowError):
                saved_at = None
        category_raw = self._header_value("X-Category-Id", "").strip()
        category_id: int | None = None
        if category_raw:
            if not category_raw.isdigit() or not store.get_category(conn, int(category_raw)):
                self._json(400, {"ok": False, "error": "Выбранный раздел не найден"})
                return
            category_id = int(category_raw)
        tags_raw = self._header_value("X-Tags", "").strip()
        try:
            result = import_bytes(
                conn, self.server.data_dir, raw, filename, saved_at=saved_at
            )
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            traceback.print_exc()
            self._json(500, {"ok": False, "error": f"Не удалось импортировать файл: {exc}"})
            return
        article_id = result.get("id")
        if article_id and (category_id is not None or tags_raw):
            if category_id is not None:
                store.assign_category(conn, int(article_id), category_id)
            if tags_raw:
                if result.get("status") == "duplicate":
                    existing = store.get_article(conn, int(article_id))
                    existing_tags = existing["tags"] if existing and existing["tags"] else ""
                    store.update_tags(conn, int(article_id), f"{existing_tags}, {tags_raw}")
                else:
                    store.update_tags(conn, int(article_id), tags_raw)
            if result.get("status") != "duplicate":
                result["category_id"] = category_id
                row = store.get_article(conn, int(article_id))
                result["tags"] = row["tags"] if row else ""
        self._json(200, result)


def run_server(data_dir: Path, db_path: Path, host: str, port: int) -> None:
    server = KBHTTPServer((host, port), KBHandler, data_dir=data_dir, db_path=db_path)
    print(f"База знаний запущена: http://{host}:{port}", flush=True)
    print(f"Данные: {data_dir}", flush=True)
    print("Остановить: Ctrl+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")
    finally:
        server.server_close()
