"""Хранилище: SQLite, разделы, статьи, ссылки и вложения."""
from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import sqlite3
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES categories(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_hash TEXT NOT NULL UNIQUE,
    stored_name TEXT NOT NULL,
    original_name TEXT NOT NULL,
    title TEXT NOT NULL,
    source_url TEXT,
    site TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    saved_at TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    format TEXT NOT NULL DEFAULT 'html',
    page_count INTEGER NOT NULL DEFAULT 0,
    image_width INTEGER NOT NULL DEFAULT 0,
    image_height INTEGER NOT NULL DEFAULT 0,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    tags TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    text_length INTEGER NOT NULL DEFAULT 0,
    note_content TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    original_name TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    mime TEXT NOT NULL DEFAULT 'application/octet-stream',
    size INTEGER NOT NULL DEFAULT 0,
    uploaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('article', 'video', 'file', 'web')),
    title TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    target_article_id INTEGER REFERENCES articles(id) ON DELETE CASCADE,
    file_id INTEGER REFERENCES files(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_categories_parent ON categories(parent_id);
CREATE INDEX IF NOT EXISTS idx_articles_category ON articles(category_id);
CREATE INDEX IF NOT EXISTS idx_articles_saved_at ON articles(saved_at);
CREATE INDEX IF NOT EXISTS idx_links_article ON links(article_id);
CREATE INDEX IF NOT EXISTS idx_links_target ON links(target_article_id);
CREATE INDEX IF NOT EXISTS idx_links_file ON links(file_id);
CREATE INDEX IF NOT EXISTS idx_files_article ON files(article_id);

CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
    title_stem,
    text_stem,
    tags_stem,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""

_ALL = object()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _migrate_categories_schema(conn: sqlite3.Connection) -> None:
    """Перестраивает старую таблицу categories (без parent_id и с UNIQUE по имени)."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'categories'"
    ).fetchone()
    if not row:
        return
    ddl = row["sql"] or ""
    if "parent_id" in ddl.lower():
        return

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.executescript(
            """
            BEGIN;
            CREATE TABLE categories_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                parent_id INTEGER REFERENCES categories(id) ON DELETE CASCADE,
                position INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO categories_new (id, name, parent_id, position)
                SELECT id, name, NULL, position FROM categories;
            DROP TABLE categories;
            ALTER TABLE categories_new RENAME TO categories;
            COMMIT;
            """
        )
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode = WAL")
    _migrate_categories_schema(conn)
    conn.executescript(SCHEMA)
    # Миграция баз, созданных до поддержки PDF и изображений.
    _ensure_column(conn, "articles", "format", "TEXT NOT NULL DEFAULT 'html'")
    _ensure_column(conn, "articles", "page_count", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "articles", "image_width", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "articles", "image_height", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "articles", "note_content", "TEXT NOT NULL DEFAULT ''")
    conn.commit()


# --------------------------------------------------------------------------
# Разделы (области знаний)
# --------------------------------------------------------------------------

def _clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", (name or "").replace("\xa0", " ")).strip()
    if not name:
        raise ValueError("Название раздела не может быть пустым")
    if len(name) > 80:
        raise ValueError("Название раздела слишком длинное (максимум 80 символов)")
    return name


def list_categories(
    conn: sqlite3.Connection, parent_id: int | None | object = _ALL
) -> list[sqlite3.Row]:
    if parent_id is _ALL:
        return conn.execute(
            """SELECT * FROM categories
               ORDER BY (parent_id IS NOT NULL), position, name COLLATE NOCASE"""
        ).fetchall()
    if parent_id is None:
        return conn.execute(
            """SELECT * FROM categories WHERE parent_id IS NULL
               ORDER BY position, name COLLATE NOCASE"""
        ).fetchall()
    return conn.execute(
        """SELECT * FROM categories WHERE parent_id = ?
           ORDER BY position, name COLLATE NOCASE""",
        (parent_id,),
    ).fetchall()


def category_tree(
    conn: sqlite3.Connection,
) -> tuple[list[sqlite3.Row], dict[int, list[sqlite3.Row]]]:
    """Возвращает (разделы верхнего уровня, {id родителя: подразделы})."""
    categories = list_categories(conn)
    tops = [c for c in categories if c["parent_id"] is None]
    children: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for category in categories:
        if category["parent_id"] is not None:
            children[category["parent_id"]].append(category)
    return tops, dict(children)


def get_category(conn: sqlite3.Connection, category_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()


def _category_name_taken(
    conn: sqlite3.Connection, name: str, parent_id: int | None, exclude_id: int | None = None
) -> bool:
    sql = "SELECT id FROM categories WHERE parent_id IS ? AND name = ? COLLATE NOCASE"
    params: list[object] = [parent_id, name]
    if exclude_id is not None:
        sql += " AND id != ?"
        params.append(exclude_id)
    return conn.execute(sql, params).fetchone() is not None


def create_category(
    conn: sqlite3.Connection, name: str, parent_id: int | None = None
) -> int:
    name = _clean_name(name)
    if parent_id is not None:
        parent = get_category(conn, parent_id)
        if not parent:
            raise ValueError("Родительский раздел не найден")
        if parent["parent_id"] is not None:
            raise ValueError("Подразделы можно создавать только внутри раздела верхнего уровня")
    if _category_name_taken(conn, name, parent_id):
        raise ValueError(
            "Раздел с таким названием уже есть"
            if parent_id is None
            else "Подраздел с таким названием уже есть в этом разделе"
        )
    position = conn.execute(
        "SELECT COALESCE(MAX(position), -1) + 1 FROM categories WHERE parent_id IS ?",
        (parent_id,),
    ).fetchone()[0]
    with conn:
        cur = conn.execute(
            "INSERT INTO categories (name, parent_id, position) VALUES (?, ?, ?)",
            (name, parent_id, position),
        )
    return int(cur.lastrowid)


def rename_category(conn: sqlite3.Connection, category_id: int, name: str) -> bool:
    name = _clean_name(name)
    row = get_category(conn, category_id)
    if not row:
        return False
    if _category_name_taken(conn, name, row["parent_id"], exclude_id=category_id):
        raise ValueError(
            "Раздел с таким названием уже есть"
            if row["parent_id"] is None
            else "Подраздел с таким названием уже есть в этом разделе"
        )
    with conn:
        cur = conn.execute("UPDATE categories SET name = ? WHERE id = ?", (name, category_id))
    return cur.rowcount > 0


def delete_category(conn: sqlite3.Connection, category_id: int) -> bool:
    # Подразделы удаляются каскадом (parent_id ON DELETE CASCADE),
    # материалы из удалённых разделов переходят в «Без раздела».
    with conn:
        cur = conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
    return cur.rowcount > 0


def category_ids_with_subs(conn: sqlite3.Connection, category_id: int) -> list[int]:
    """ID раздела и его подразделов (один уровень вложенности)."""
    children = conn.execute(
        "SELECT id FROM categories WHERE parent_id = ? ORDER BY position, name COLLATE NOCASE",
        (category_id,),
    ).fetchall()
    return [category_id] + [int(row["id"]) for row in children]


# --------------------------------------------------------------------------
# Статьи
# --------------------------------------------------------------------------

_ARTICLE_SELECT = """
SELECT a.*, c.name AS category_name, c.parent_id AS category_parent_id,
       pc.name AS parent_category_name
FROM articles a
LEFT JOIN categories c ON c.id = a.category_id
LEFT JOIN categories pc ON pc.id = c.parent_id
"""


def list_articles(
    conn: sqlite3.Connection, category_id: int | None | object = _ALL
) -> list[sqlite3.Row]:
    if category_id is _ALL:
        return conn.execute(
            _ARTICLE_SELECT + " ORDER BY a.saved_at DESC, a.id DESC"
        ).fetchall()
    if category_id is None:
        return conn.execute(
            _ARTICLE_SELECT + " WHERE a.category_id IS NULL ORDER BY a.saved_at DESC, a.id DESC"
        ).fetchall()
    return conn.execute(
        _ARTICLE_SELECT + " WHERE a.category_id = ? ORDER BY a.saved_at DESC, a.id DESC",
        (category_id,),
    ).fetchall()


def get_article(conn: sqlite3.Connection, article_id: int) -> sqlite3.Row | None:
    return conn.execute(_ARTICLE_SELECT + " WHERE a.id = ?", (article_id,)).fetchone()


def assign_category(conn: sqlite3.Connection, article_id: int, category_id: int | None) -> bool:
    if category_id is not None:
        if not get_category(conn, category_id):
            raise ValueError("Раздел не найден")
    with conn:
        cur = conn.execute(
            "UPDATE articles SET category_id = ? WHERE id = ?", (category_id, article_id)
        )
    return cur.rowcount > 0


def _clean_title(title: str) -> str:
    title = re.sub(r"\s+", " ", (title or "").replace("\xa0", " ")).strip()
    if not title:
        raise ValueError("Название статьи не может быть пустым")
    if len(title) > 300:
        title = title[:299].rstrip() + "…"
    return title


def update_title(conn: sqlite3.Connection, article_id: int, title: str) -> bool:
    from .search import index_article

    title = _clean_title(title)
    row = conn.execute(
        "SELECT title, text, tags FROM articles WHERE id = ?", (article_id,)
    ).fetchone()
    if not row:
        return False
    with conn:
        cur = conn.execute("UPDATE articles SET title = ? WHERE id = ?", (title, article_id))
        index_article(conn, article_id, title, row["text"], row["tags"])
    return cur.rowcount > 0


def normalize_tags(tags: str) -> str:
    result: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[,;\n]+", tags or ""):
        tag = re.sub(r"\s+", " ", part.replace("\xa0", " ")).strip().lstrip("#").strip()
        if not tag:
            continue
        tag = tag[:40]
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(tag)
        if len(result) >= 25:
            break
    return ", ".join(result)


def update_tags(conn: sqlite3.Connection, article_id: int, tags: str) -> bool:
    from .search import index_article

    tags = normalize_tags(tags)
    row = conn.execute(
        "SELECT title, text FROM articles WHERE id = ?", (article_id,)
    ).fetchone()
    if not row:
        return False
    with conn:
        cur = conn.execute("UPDATE articles SET tags = ? WHERE id = ?", (tags, article_id))
        index_article(conn, article_id, row["title"], row["text"], tags)
    return cur.rowcount > 0


def delete_article(conn: sqlite3.Connection, data_dir: Path, article_id: int) -> bool:
    row = conn.execute(
        "SELECT stored_name FROM articles WHERE id = ?", (article_id,)
    ).fetchone()
    if not row:
        return False
    file_rows = conn.execute(
        "SELECT stored_name FROM files WHERE article_id = ?", (article_id,)
    ).fetchall()

    with conn:
        conn.execute("DELETE FROM articles_fts WHERE rowid = ?", (article_id,))
        cur = conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
    if cur.rowcount == 0:
        return False

    for path in [data_dir / "articles" / row["stored_name"]] + [
        data_dir / "files" / f["stored_name"] for f in file_rows
    ]:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass
    return True


_NOTE_VIEW_CSS = """
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:#fff;color:#1b2430;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans",Ubuntu,Cantarell,"DejaVu Sans",Arial,sans-serif;font-size:16px;line-height:1.65}
body{padding:28px 20px 48px}
.kb-note-body{max-width:860px;margin:0 auto;overflow-wrap:anywhere}
.kb-note-body h1{font-size:30px;line-height:1.25;margin:0 0 18px;letter-spacing:-.02em}
.kb-note-body h2{font-size:23px;line-height:1.3;margin:24px 0 12px}
.kb-note-body h3{font-size:19px;line-height:1.35;margin:20px 0 10px}
.kb-note-body h4,.kb-note-body h5,.kb-note-body h6{font-size:16px;margin:16px 0 8px}
.kb-note-body p{margin:0 0 12px}
.kb-note-body ul,.kb-note-body ol{padding-left:26px;margin:0 0 12px}
.kb-note-body li{margin:3px 0}
.kb-note-body a{color:#2f6fed}
.kb-note-body img{max-width:100%;height:auto;border-radius:8px}
.kb-note-body blockquote{margin:14px 0;padding:8px 16px;border-left:4px solid #cfd9e8;border-radius:0 8px 8px 0;background:#f7f9fc;color:#4a5565}
.kb-note-body pre{margin:12px 0;padding:12px 14px;border-radius:9px;background:#f4f6f9;overflow:auto;font-size:13.5px;line-height:1.5}
.kb-note-body code{padding:1px 5px;border-radius:5px;background:#f1f3f7;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.92em}
.kb-note-body pre code{padding:0;background:transparent}
.kb-note-body table{width:100%;margin:14px 0;border-collapse:collapse;font-size:14.5px}
.kb-note-body th,.kb-note-body td{padding:7px 10px;border:1px solid #dfe5ee;text-align:left;vertical-align:top}
.kb-note-body th{background:#f5f7fb;font-weight:600}
.kb-note-body hr{margin:20px 0;border:0;border-top:1px solid #e1e6ed}
.kb-note-body details{margin:10px 0;padding:8px 12px;border:1px solid #e1e6ed;border-radius:8px}
.kb-note-body summary{cursor:pointer;font-weight:600}
@media(max-width:600px){body{padding:18px 14px 36px}.kb-note-body h1{font-size:25px}}
"""


def _sanitize_note_html(value: str) -> str:
    cleaned = value or ""
    cleaned = re.sub(
        r"(?is)<\s*(script|style|iframe|object|embed|form)\b[^>]*>.*?<\s*/\s*\1\s*>",
        "",
        cleaned,
    )
    cleaned = re.sub(
        r"(?is)<\s*(script|style|iframe|object|embed|form)\b[^>]*/\s*>", "", cleaned
    )
    cleaned = re.sub(r"(?is)</?(?:html|head|body)\b[^>]*>", "", cleaned)

    def clean_tag(match: re.Match) -> str:
        tag = match.group(0)
        tag = re.sub(
            r"""(?is)\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", "", tag
        )
        tag = re.sub(
            r"""(?is)(href|src)\s*=\s*(["'])\s*javascript:[^"']*\2""",
            r"\1=\2#\2",
            tag,
        )
        return tag

    return re.sub(r"<[^>]+>", clean_tag, cleaned)


def _render_note_html(stored_name: str, vanilla_html: str) -> bytes:
    body = _sanitize_note_html(vanilla_html)
    document = f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Заметка</title>
<!-- kb-note:{stored_name} -->
<style>{_NOTE_VIEW_CSS}</style>
</head>
<body class="kb-note">
<article class="kb-note-body">
{body}
</article>
</body>
</html>
"""
    return document.encode("utf-8")


def _note_extracted(view_bytes: bytes) -> tuple[str, str]:
    from .extract import extract_html

    text = extract_html(view_bytes).get("text", "")
    clean = re.sub(r"\s+", " ", text).strip()
    description = clean
    if len(description) > 300:
        description = description[:299].rstrip() + "…"
    return text, description


def _note_original_name(title: str) -> str:
    stem = safe_filename(title)[:130].strip()
    if not stem:
        stem = "note"
    if stem.lower().endswith(".html"):
        return stem
    return stem + ".html"


def create_note(
    conn: sqlite3.Connection,
    data_dir: Path,
    title: str,
    note_content: str,
    vanilla_html: str,
    category_id: int | None = None,
    tags: str = "",
) -> int:
    from .search import index_article

    if not (title or "").strip():
        raise ValueError("Название заметки не может быть пустым")
    title = _clean_title(title)
    if category_id is not None:
        category_id = int(category_id)
        if get_category(conn, category_id) is None:
            raise ValueError("Раздел не найден")
    tags = normalize_tags(tags)
    note_uuid = uuid.uuid4().hex
    stored_name = f"note-{note_uuid}.html"
    view_bytes = _render_note_html(stored_name, vanilla_html)
    text, description = _note_extracted(view_bytes)
    file_hash = hashlib.sha256(view_bytes).hexdigest()

    data_dir = Path(data_dir)
    articles_dir = data_dir / "articles"
    articles_dir.mkdir(parents=True, exist_ok=True)
    target = articles_dir / stored_name
    tmp_path = articles_dir / f".{stored_name}.{uuid.uuid4().hex}.tmp"
    tmp_path.write_bytes(view_bytes)
    now = now_iso()
    try:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO articles
                    (file_hash, stored_name, original_name, title, source_url, site,
                     description, saved_at, imported_at, file_size, format, page_count,
                     image_width, image_height, category_id, tags, text, text_length, note_content)
                VALUES (?, ?, ?, ?, NULL, 'Заметка', ?, ?, ?, ?, 'note', 0, 0, 0, ?, ?, ?, ?, ?)
                """,
                (
                    file_hash,
                    stored_name,
                    _note_original_name(title),
                    title,
                    description,
                    now,
                    now,
                    len(view_bytes),
                    category_id,
                    tags,
                    text,
                    len(text),
                    note_content or "",
                ),
            )
            article_id = int(cur.lastrowid)
            index_article(conn, article_id, title, text, tags)
            tmp_path.replace(target)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    return article_id


def update_note(
    conn: sqlite3.Connection,
    data_dir: Path,
    article_id: int,
    title: str,
    note_content: str,
    vanilla_html: str,
    category_id: int | None = None,
    tags: str = "",
) -> int:
    from .search import index_article

    if not (title or "").strip():
        raise ValueError("Название заметки не может быть пустым")
    title = _clean_title(title)
    row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
    if not row:
        raise LookupError("Заметка не найдена")
    if row["format"] != "note":
        raise ValueError("Материал не является заметкой")
    if category_id is not None:
        category_id = int(category_id)
        if get_category(conn, category_id) is None:
            raise ValueError("Раздел не найден")
    tags = normalize_tags(tags)
    stored_name = row["stored_name"]
    view_bytes = _render_note_html(stored_name, vanilla_html)
    text, description = _note_extracted(view_bytes)
    file_hash = hashlib.sha256(view_bytes).hexdigest()
    now = now_iso()

    articles_dir = Path(data_dir) / "articles"
    target = articles_dir / stored_name
    tmp_path = articles_dir / f".{stored_name}.{uuid.uuid4().hex}.tmp"
    tmp_path.write_bytes(view_bytes)
    try:
        with conn:
            cur = conn.execute(
                """
                UPDATE articles
                   SET file_hash = ?, title = ?, original_name = ?, description = ?,
                       imported_at = ?, file_size = ?, category_id = ?, tags = ?,
                       text = ?, text_length = ?, note_content = ?,
                       source_url = NULL, site = 'Заметка'
                 WHERE id = ?
                """,
                (
                    file_hash,
                    title,
                    _note_original_name(title),
                    description,
                    now,
                    len(view_bytes),
                    category_id,
                    tags,
                    text,
                    len(text),
                    note_content or "",
                    article_id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError("Заметка не найдена")
            index_article(conn, article_id, title, text, tags)
            tmp_path.replace(target)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    return article_id


def stats(conn: sqlite3.Connection) -> dict[str, int]:
    def count(sql: str) -> int:
        return int(conn.execute(sql).fetchone()[0])

    return {
        "articles": count("SELECT COUNT(*) FROM articles"),
        "pdfs": count("SELECT COUNT(*) FROM articles WHERE format = 'pdf'"),
        "images": count("SELECT COUNT(*) FROM articles WHERE format = 'image'"),
        "notes": count("SELECT COUNT(*) FROM articles WHERE format = 'note'"),
        "categories": count("SELECT COUNT(*) FROM categories"),
        "links": count("SELECT COUNT(*) FROM links"),
        "files": count("SELECT COUNT(*) FROM files"),
        "bytes": count("SELECT COALESCE(SUM(file_size), 0) FROM articles"),
    }


# --------------------------------------------------------------------------
# Ссылки и материалы
# --------------------------------------------------------------------------

def list_links(conn: sqlite3.Connection, article_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT l.id, l.kind, l.title, l.url, l.target_article_id, l.file_id,
               ta.title AS target_title,
               f.original_name AS file_name, f.stored_name AS file_stored,
               f.size AS file_size
        FROM links l
        LEFT JOIN articles ta ON ta.id = l.target_article_id
        LEFT JOIN files f ON f.id = l.file_id
        WHERE l.article_id = ?
        ORDER BY l.id
        """,
        (article_id,),
    ).fetchall()


def normalize_url(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        raise ValueError("Укажите ссылку")
    if value.startswith("//"):
        value = "https:" + value
    elif not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", value):
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Допустимы только ссылки http:// или https://")
    return value


def add_link_article(
    conn: sqlite3.Connection, article_id: int, target_id: int, title: str = ""
) -> int:
    if target_id == article_id:
        raise ValueError("Нельзя сослаться на эту же статью")
    target = conn.execute("SELECT title FROM articles WHERE id = ?", (target_id,)).fetchone()
    if not target:
        raise ValueError("Выбранная статья не найдена")
    title = re.sub(r"\s+", " ", title or "").strip() or target["title"]
    if len(title) > 300:
        title = title[:299].rstrip() + "…"
    with conn:
        cur = conn.execute(
            """INSERT INTO links (article_id, kind, title, target_article_id, created_at)
               VALUES (?, 'article', ?, ?, ?)""",
            (article_id, title, target_id, now_iso()),
        )
    return int(cur.lastrowid)


def add_link_url(
    conn: sqlite3.Connection, article_id: int, kind: str, title: str, url: str
) -> int:
    if kind not in ("video", "web"):
        raise ValueError("Неизвестный тип ссылки")
    url = normalize_url(url)
    title = re.sub(r"\s+", " ", title or "").strip() or url
    if len(title) > 300:
        title = title[:299].rstrip() + "…"
    with conn:
        cur = conn.execute(
            """INSERT INTO links (article_id, kind, title, url, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (article_id, kind, title, url, now_iso()),
        )
    return int(cur.lastrowid)


def safe_filename(name: str) -> str:
    name = os.path.basename((name or "").replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f]+", "", name).strip().strip(".")
    if not name:
        name = "file"
    if len(name) > 160:
        stem, ext = os.path.splitext(name)
        name = stem[: 160 - len(ext)] + ext
    return name


def add_file_link(
    conn: sqlite3.Connection,
    data_dir: Path,
    article_id: int,
    title: str,
    filename: str,
    data: bytes,
    mime: str = "",
) -> int:
    filename = safe_filename(filename)
    ext = os.path.splitext(filename)[1].lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,12}", ext):
        ext = ""
    stored_name = uuid.uuid4().hex + ext
    mime = mime or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    target_dir = data_dir / "files"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / stored_name
    title = re.sub(r"\s+", " ", title or "").strip() or filename
    if len(title) > 300:
        title = title[:299].rstrip() + "…"

    target_path.write_bytes(data)
    try:
        with conn:
            cur = conn.execute(
                """INSERT INTO files (article_id, original_name, stored_name, mime, size, uploaded_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (article_id, filename, stored_name, mime, len(data), now_iso()),
            )
            file_id = int(cur.lastrowid)
            cur = conn.execute(
                """INSERT INTO links (article_id, kind, title, file_id, created_at)
                   VALUES (?, 'file', ?, ?, ?)""",
                (article_id, title, file_id, now_iso()),
            )
            link_id = int(cur.lastrowid)
    except Exception:
        try:
            target_path.unlink()
        except OSError:
            pass
        raise
    return link_id


def get_file(conn: sqlite3.Connection, file_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()


def delete_link(
    conn: sqlite3.Connection, data_dir: Path, link_id: int, article_id: int | None = None
) -> bool:
    row = conn.execute("SELECT * FROM links WHERE id = ?", (link_id,)).fetchone()
    if not row:
        return False
    if article_id is not None and row["article_id"] != article_id:
        return False

    file_to_remove: str | None = None
    with conn:
        conn.execute("DELETE FROM links WHERE id = ?", (link_id,))
        if row["file_id"] is not None:
            left = conn.execute(
                "SELECT COUNT(*) FROM links WHERE file_id = ?", (row["file_id"],)
            ).fetchone()[0]
            if left == 0:
                f = conn.execute(
                    "SELECT stored_name FROM files WHERE id = ?", (row["file_id"],)
                ).fetchone()
                if f:
                    file_to_remove = f["stored_name"]
                conn.execute("DELETE FROM files WHERE id = ?", (row["file_id"],))

    if file_to_remove:
        try:
            (data_dir / "files" / file_to_remove).unlink()
        except OSError:
            pass
    return True
