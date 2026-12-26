"""Полнотекстовый поиск: индексация в FTS5, запросы и сниппеты."""
from __future__ import annotations

import functools
import html
import re
import sqlite3

from .stemming import stem_text, stems_for_query, tokenize

# Поля: заголовок, текст, теги. Вес заголовка и тегов выше, чем текста.
_BM25_WEIGHTS = "10.0, 1.0, 5.0"

_ROW_SELECT = """
SELECT a.id, a.title, a.site, a.source_url, a.saved_at, a.tags, a.description,
       a.text, a.text_length, a.category_id, a.file_size, a.stored_name,
       a.format, a.page_count, a.image_width, a.image_height,
       c.name AS category_name, c.parent_id AS category_parent_id,
       pc.name AS parent_category_name
FROM articles a
LEFT JOIN categories c ON c.id = a.category_id
LEFT JOIN categories pc ON pc.id = c.parent_id
"""


def index_article(
    conn: sqlite3.Connection, article_id: int, title: str, text: str, tags: str
) -> None:
    """Переиндексирует одну статью. Транзакцией управляет вызывающий код."""
    conn.execute("DELETE FROM articles_fts WHERE rowid = ?", (article_id,))
    conn.execute(
        """INSERT INTO articles_fts(rowid, title_stem, text_stem, tags_stem)
           VALUES (?, ?, ?, ?)""",
        (article_id, stem_text(title), stem_text(text), stem_text(tags)),
    )


def reindex_all(conn: sqlite3.Connection) -> int:
    rows = conn.execute("SELECT id, title, text, tags FROM articles").fetchall()
    with conn:
        conn.execute("DELETE FROM articles_fts")
        for row in rows:
            index_article(conn, row["id"], row["title"], row["text"], row["tags"])
    return len(rows)


def _build_fts_query(stems: list[str]) -> str:
    parts: list[str] = []
    for stem in stems:
        token = '"' + stem.replace('"', "") + '"'
        # Для коротких стеммов префиксный поиск даёт слишком много шума.
        if len(stem) >= 3:
            token += "*"
        parts.append(token)
    return "{title_stem text_stem tags_stem} : (" + " AND ".join(parts) + ")"


def _fallback_search(
    conn: sqlite3.Connection,
    raw_tokens: list[str],
    category_id: int | None = None,
    all_categories: bool = True,
    category_ids: list[int] | None = None,
) -> list[sqlite3.Row]:
    """Запасной поиск по подстрокам, если FTS не дал результатов."""
    if not raw_tokens:
        return []
    tokens = [t.lower() for t in raw_tokens]

    clauses: list[str] = []
    params: list[object] = []
    if category_ids is not None:
        if not category_ids:
            return []
        placeholders = ",".join("?" for _ in category_ids)
        clauses.append(f"a.category_id IN ({placeholders})")
        params.extend(category_ids)
    elif category_id is not None:
        clauses.append("a.category_id = ?")
        params.append(category_id)
    elif not all_categories:
        clauses.append("a.category_id IS NULL")

    sql = _ROW_SELECT
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY a.saved_at DESC, a.id DESC"
    rows = conn.execute(sql, params).fetchall()
    result: list[sqlite3.Row] = []
    for row in rows:
        haystack = "\n".join(
            (row["title"] or "", row["text"] or "", row["tags"] or "")
        ).lower()
        if all(token in haystack for token in tokens):
            result.append(row)
    return result


def search_articles(
    conn: sqlite3.Connection,
    query: str,
    category_id: int | None = None,
    limit: int = 100,
    all_categories: bool = True,
    category_ids: list[int] | None = None,
) -> tuple[list[str], list[sqlite3.Row]]:
    """Возвращает (стеммы запроса, найденные статьи).

    category_ids — список ID разделов (например, раздел вместе с подразделами).
    category_id=None означает «все разделы», если all_categories=True,
    и «только без раздела», если all_categories=False.
    """
    query = (query or "").strip()
    stems = stems_for_query(query)
    if not stems:
        return [], []

    conditions: list[str] = []
    params: list[object] = [_build_fts_query(stems)]
    if category_ids is not None:
        if not category_ids:
            return [], []
        placeholders = ",".join("?" for _ in category_ids)
        conditions.append(f"a.category_id IN ({placeholders})")
        params.extend(category_ids)
    elif category_id is not None:
        conditions.append("a.category_id = ?")
        params.append(category_id)
    elif not all_categories:
        conditions.append("a.category_id IS NULL")
    where_extra = (" AND " + " AND ".join(conditions)) if conditions else ""

    sql = f"""
        SELECT a.id, a.title, a.site, a.source_url, a.saved_at, a.tags, a.description,
               a.text, a.text_length, a.category_id, a.file_size, a.stored_name,
               a.format, a.page_count, a.image_width, a.image_height,
               c.name AS category_name, c.parent_id AS category_parent_id,
               pc.name AS parent_category_name,
               bm25(articles_fts, {_BM25_WEIGHTS}) AS rank
        FROM articles_fts
        JOIN articles a ON a.id = articles_fts.rowid
        LEFT JOIN categories c ON c.id = a.category_id
        LEFT JOIN categories pc ON pc.id = c.parent_id
        WHERE articles_fts MATCH ?{where_extra}
        ORDER BY rank
        LIMIT ?
    """
    params.append(limit)

    rows: list[sqlite3.Row] = []
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError:
        rows = []

    if not rows:
        rows = _fallback_search(
            conn,
            tokenize(query),
            category_id=category_id,
            all_categories=all_categories,
            category_ids=category_ids,
        )[:limit]
    return stems, rows


@functools.lru_cache(maxsize=256)
def _snippet_pattern(stems_tuple: tuple[str, ...]) -> re.Pattern[str]:
    """Регулярка для поиска и подсветки словоформ запроса.

    Стеммы Snowball — это основы слов, поэтому совпадение ищется по началу
    слова без медленного стемминга каждого токена текста.
    """
    parts: list[str] = []
    for stem in sorted(set(stems_tuple), key=len, reverse=True):
        escaped = re.escape(stem)
        # Для коротких стеммов FTS ищет точное слово, для остальных — префикс.
        parts.append(escaped + r"[^\W_]*" if len(stem) >= 3 else escaped)
    return re.compile(
        r"(?<!\w)(?:" + "|".join(parts) + r")", re.IGNORECASE | re.UNICODE
    )


def make_snippet(text: str, stems: list[str], width: int = 300) -> str:
    """Безопасный HTML-сниппет с подсветкой совпадений.

    Не копирует и не нормализует весь текст статьи: сначала в C-скоростном
    режиме находится первое совпадение, а очищается только небольшое окно.
    """
    if not text or not stems:
        return ""

    pattern = _snippet_pattern(tuple(stems))
    match = pattern.search(text)

    if match is not None:
        start = max(0, match.start() - width // 3)
        end = min(len(text), start + width)
        if start > 0:
            space = re.search(r"\s", text[start:match.start()])
            if space is not None:
                start += space.end()
        if end < len(text):
            tail_spaces = list(re.finditer(r"\s", text[match.end():end]))
            if tail_spaces:
                end = match.end() + tail_spaces[-1].start()
        fragment = text[start:end]
        prefix = "… " if start > 0 else ""
        suffix = " …" if end < len(text) else ""
    else:
        fragment = text[:width]
        prefix = ""
        suffix = " …" if len(text) > len(fragment) else ""

    clean = re.sub(r"\s+", " ", fragment).strip()
    if not clean:
        return ""

    out: list[str] = []
    last = 0
    for m in pattern.finditer(clean):
        out.append(html.escape(clean[last:m.start()]))
        out.append("<mark>" + html.escape(m.group(0)) + "</mark>")
        last = m.end()
    out.append(html.escape(clean[last:]))
    return prefix + "".join(out) + suffix
