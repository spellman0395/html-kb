"""Импорт сохранённых HTML-страниц, PDF-документов и изображений JPEG/PNG."""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .extract import extract_html
from .imageextract import IMAGE_SUFFIXES, detect_image, extract_image
from .pdfextract import extract_pdf
from .search import index_article
from .store import now_iso, safe_filename

IMPORT_SUFFIXES = {".html", ".htm", ".pdf"} | IMAGE_SUFFIXES
HTML_SUFFIXES = {".html", ".htm"}
PDF_MAGIC = b"%PDF-"


def _duplicate_result(conn: sqlite3.Connection, digest: str) -> dict | None:
    existing = conn.execute(
        "SELECT id, title FROM articles WHERE file_hash = ?", (digest,)
    ).fetchone()
    if not existing:
        return None
    return {
        "status": "duplicate",
        "id": int(existing["id"]),
        "title": existing["title"],
        "file_hash": digest,
    }


def import_bytes(
    conn: sqlite3.Connection,
    data_dir: Path,
    raw: bytes,
    original_name: str,
    saved_at: str | None = None,
) -> dict:
    """Импортирует HTML, PDF или изображение из памяти. status: imported / duplicate."""
    raw = bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()

    duplicate = _duplicate_result(conn, digest)
    if duplicate:
        return duplicate

    original_name = safe_filename(original_name or "page.html")
    suffix = Path(original_name).suffix.lower()
    is_pdf = raw.lstrip()[:5] == PDF_MAGIC
    image_kind = None if is_pdf else detect_image(raw)
    if suffix == ".pdf" and not is_pdf:
        raise ValueError("Файл с расширением .pdf не является корректным PDF")
    if suffix in IMAGE_SUFFIXES and not image_kind:
        raise ValueError(
            "Файл с расширением изображения не является корректным JPEG или PNG"
        )

    if is_pdf:
        fmt, ext = "pdf", ".pdf"
    elif image_kind:
        fmt = "image"
        ext = ".png" if image_kind == "png" else ".jpg"
    else:
        fmt, ext = "html", ".html"

    stored_name = digest + ext
    articles_dir = data_dir / "articles"
    articles_dir.mkdir(parents=True, exist_ok=True)
    target = articles_dir / stored_name
    created_file = False
    if not target.exists():
        tmp = articles_dir / (digest + ".tmp")
        tmp.write_bytes(raw)
        tmp.replace(target)
        created_file = True

    try:
        if is_pdf:
            info = extract_pdf(target, original_name)
            title = info["title"] or (Path(original_name).stem or "PDF-документ")
            if len(title) > 300:
                title = title[:299].rstrip() + "…"
            description = info["description"]
            text = info["text"]
            source_url = None
            site = "PDF-документ"
            page_count = int(info.get("pages", 0) or 0)
            image_width = image_height = 0
        elif fmt == "image":
            info = extract_image(raw, original_name)
            title = (info["title"] or "Изображение").strip() or "Изображение"
            if len(title) > 300:
                title = title[:299].rstrip() + "…"
            description = ""
            text = ""
            source_url = None
            site = "Изображение"
            page_count = 0
            image_width = int(info.get("width", 0) or 0)
            image_height = int(info.get("height", 0) or 0)
        else:
            info = extract_html(raw)
            fallback_title = Path(original_name).stem or "Без названия"
            title = (info["title"] or fallback_title).strip() or "Без названия"
            if len(title) > 300:
                title = title[:299].rstrip() + "…"
            description = info["description"]
            text = info["text"]
            source_url = info["source_url"]
            site = info["site"] or "локальный файл"
            page_count = 0
            image_width = image_height = 0

        try:
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO articles
                        (file_hash, stored_name, original_name, title, source_url, site,
                         description, saved_at, imported_at, file_size, format, page_count,
                         image_width, image_height, tags, text, text_length)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)
                    """,
                    (
                        digest,
                        stored_name,
                        original_name,
                        title,
                        source_url,
                        site,
                        description,
                        saved_at or now_iso(),
                        now_iso(),
                        len(raw),
                        fmt,
                        page_count,
                        image_width,
                        image_height,
                        text,
                        len(text),
                    ),
                )
                article_id = int(cur.lastrowid)
                index_article(conn, article_id, title, text, "")
        except sqlite3.IntegrityError:
            # Файл уже импортирован параллельно другим запросом.
            duplicate = _duplicate_result(conn, digest)
            if duplicate:
                return duplicate
            raise
    except Exception:
        if created_file:
            try:
                target.unlink()
            except OSError:
                pass
        raise

    return {
        "status": "imported",
        "id": article_id,
        "title": title,
        "site": site,
        "source_url": source_url,
        "file_hash": digest,
        "format": fmt,
        "pages": page_count,
        "width": image_width,
        "height": image_height,
    }


def import_path(conn: sqlite3.Connection, data_dir: Path, path: Path) -> dict:
    raw = path.read_bytes()
    saved_at = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    return import_bytes(conn, data_dir, raw, path.name, saved_at=saved_at)


def iter_import_files(paths: list[str | Path], data_dir: Path) -> Iterator[Path]:
    """Рекурсивно находит .html/.htm/.pdf/.jpg/.jpeg/.png, пропуская data_dir."""
    data_resolved = data_dir.resolve()
    seen: set[Path] = set()

    for raw_path in paths:
        p = Path(raw_path).expanduser()
        if p.is_file():
            candidates = [p]
        elif p.is_dir():
            candidates = sorted(
                (c for c in p.rglob("*") if c.is_file()),
                key=lambda c: str(c).lower(),
            )
        else:
            continue
        for candidate in candidates:
            if candidate.suffix.lower() not in IMPORT_SUFFIXES:
                continue
            if candidate.name.startswith("."):
                continue
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            try:
                resolved.relative_to(data_resolved)
                continue
            except ValueError:
                pass
            seen.add(resolved)
            yield candidate


# Совместимость со старым именем функции.
iter_html_files = iter_import_files
