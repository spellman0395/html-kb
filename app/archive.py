"""Экспорт и импорт базы знаний в ZIP-архив.

Архив содержит manifest.json (разделы, подразделы, материалы, теги, ссылки,
вложения и извлечённый текст) и все файлы: articles/<stored_name> и
files/<stored_name>. Импорт полностью заменяет текущую базу.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import uuid
import zipfile
from collections import defaultdict
from pathlib import Path, PurePosixPath

from . import store
from .search import index_article

ARCHIVE_FORMAT = "html-kb-archive"
ARCHIVE_VERSION = 1
MANIFEST_NAME = "manifest.json"
MAX_MANIFEST_BYTES = 64 * 1024 * 1024
MAX_MEMBER_BYTES = 2 * 1024 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024 * 1024
_CHUNK = 1024 * 1024


# ---------------------------------------------------------------------------
# Экспорт
# ---------------------------------------------------------------------------

def _emit(progress, **fields) -> None:
    """Передаёт прогресс операции, не позволяя ошибке колбэка сломать экспорт/импорт."""
    if progress is None:
        return
    try:
        progress(fields)
    except Exception:
        pass


def _stored_name_safe(value: str) -> bool:
    return bool(value) and "/" not in value and "\\" not in value and "\x00" not in value and value not in (".", "..")


def build_manifest(conn) -> dict:
    categories = [
        {
            "id": int(row["id"]),
            "name": row["name"],
            "parent_id": int(row["parent_id"]) if row["parent_id"] is not None else None,
            "position": int(row["position"]),
        }
        for row in store.list_categories(conn)
    ]
    cat_by_id = {c["id"]: c for c in categories}
    children: dict[int, list[dict]] = defaultdict(list)
    for category in categories:
        if category["parent_id"] is not None:
            children[category["parent_id"]].append(category)
    sections = [
        {
            "id": category["id"],
            "name": category["name"],
            "position": category["position"],
            "subsections": [
                {
                    "id": sub["id"],
                    "name": sub["name"],
                    "position": sub["position"],
                }
                for sub in children.get(category["id"], [])
            ],
        }
        for category in categories
        if category["parent_id"] is None
    ]

    articles = []
    for row in conn.execute("SELECT * FROM articles ORDER BY id").fetchall():
        category = cat_by_id.get(row["category_id"]) if row["category_id"] is not None else None
        section = None
        subsection = None
        if category is not None:
            if category["parent_id"] is None:
                section = category["name"]
            else:
                subsection = category["name"]
                parent = cat_by_id.get(category["parent_id"])
                section = parent["name"] if parent else None
        articles.append(
            {
                "id": int(row["id"]),
                "title": row["title"],
                "original_name": row["original_name"],
                "stored_name": row["stored_name"],
                "file_hash": row["file_hash"],
                "format": row["format"],
                "page_count": int(row["page_count"] or 0),
                "image_width": int(row["image_width"] or 0),
                "image_height": int(row["image_height"] or 0),
                "source_url": row["source_url"],
                "site": row["site"],
                "description": row["description"],
                "saved_at": row["saved_at"],
                "imported_at": row["imported_at"],
                "file_size": int(row["file_size"] or 0),
                "category_id": int(row["category_id"]) if row["category_id"] is not None else None,
                "section": section,
                "subsection": subsection,
                "tags": row["tags"],
                "text": row["text"],
                "text_length": int(row["text_length"] or len(row["text"] or "")),
                "note_content": row["note_content"] or "",
            }
        )

    attachments = [
        {
            "id": int(row["id"]),
            "article_id": int(row["article_id"]),
            "original_name": row["original_name"],
            "stored_name": row["stored_name"],
            "mime": row["mime"],
            "size": int(row["size"] or 0),
            "uploaded_at": row["uploaded_at"],
        }
        for row in conn.execute("SELECT * FROM files ORDER BY id").fetchall()
    ]
    links = [
        {
            "id": int(row["id"]),
            "article_id": int(row["article_id"]),
            "kind": row["kind"],
            "title": row["title"],
            "url": row["url"],
            "target_article_id": int(row["target_article_id"]) if row["target_article_id"] is not None else None,
            "file_id": int(row["file_id"]) if row["file_id"] is not None else None,
            "created_at": row["created_at"],
        }
        for row in conn.execute("SELECT * FROM links ORDER BY id").fetchall()
    ]

    return {
        "format": ARCHIVE_FORMAT,
        "version": ARCHIVE_VERSION,
        "exported_at": store.now_iso(),
        "counts": {
            "categories": len(categories),
            "articles": len(articles),
            "attachments": len(attachments),
            "links": len(links),
        },
        "sections": sections,
        "categories": categories,
        "articles": articles,
        "attachments": attachments,
        "links": links,
    }


def _zip_info(arcname: str, source: Path) -> zipfile.ZipInfo:
    try:
        parts = time.localtime(source.stat().st_mtime)[:6]
        date_time = (max(parts[0], 1980), *parts[1:])
    except (OSError, ValueError):
        date_time = time.localtime()[:6]
        date_time = (max(date_time[0], 1980), *date_time[1:])
    info = zipfile.ZipInfo(arcname, date_time=date_time)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o600 << 16
    return info


def export_archive(conn, data_dir: Path, output_path: Path, progress=None) -> dict:
    data_dir = Path(data_dir)
    output_path = Path(output_path)

    _emit(
        progress,
        stage="prepare",
        stage_title="Подготовка списка файлов",
        percent=0,
        current=0,
        total=None,
        processed_bytes=0,
        total_bytes=0,
        message="Формирование manifest.json",
    )
    manifest = build_manifest(conn)

    entries: list[tuple[str, Path, int]] = []
    for article in manifest["articles"]:
        stored_name = article["stored_name"]
        if not _stored_name_safe(stored_name):
            raise ValueError(f"Некорректное имя файла статьи: {stored_name!r}")
        source = data_dir / "articles" / stored_name
        if not source.is_file():
            raise FileNotFoundError(f"Не найден файл статьи: {source}")
        entries.append((f"articles/{stored_name}", source, source.stat().st_size))
    for attachment in manifest["attachments"]:
        stored_name = attachment["stored_name"]
        if not _stored_name_safe(stored_name):
            raise ValueError(f"Некорректное имя вложения: {stored_name!r}")
        source = data_dir / "files" / stored_name
        if not source.is_file():
            raise FileNotFoundError(f"Не найден файл вложения: {source}")
        entries.append((f"files/{stored_name}", source, source.stat().st_size))

    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    total_files = len(entries)
    total_bytes = len(manifest_bytes) + sum(size for _, _, size in entries)
    processed_bytes = 0

    def progress_percent() -> int:
        if total_bytes <= 0:
            return 95
        return min(95, 2 + int(93 * processed_bytes / total_bytes))

    _emit(
        progress,
        stage="pack",
        stage_title="Упаковка файлов в архив",
        percent=2,
        current=0,
        total=total_files,
        processed_bytes=0,
        total_bytes=total_bytes,
        message="Запись manifest.json",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f".{output_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as archive:
            archive.writestr(MANIFEST_NAME, manifest_bytes)
            processed_bytes += len(manifest_bytes)
            _emit(
                progress,
                stage="pack",
                stage_title="Упаковка файлов в архив",
                percent=progress_percent(),
                current=0,
                total=total_files,
                processed_bytes=processed_bytes,
                total_bytes=total_bytes,
                message=f"manifest.json записан · файлов: {total_files}",
            )
            for index, (arcname, source, _size) in enumerate(entries, 1):
                info = _zip_info(arcname, source)
                with archive.open(info, "w") as target, open(source, "rb") as src:
                    while True:
                        chunk = src.read(_CHUNK)
                        if not chunk:
                            break
                        target.write(chunk)
                        processed_bytes += len(chunk)
                        _emit(
                            progress,
                            stage="pack",
                            stage_title="Упаковка файлов в архив",
                            percent=progress_percent(),
                            current=index - 1,
                            total=total_files,
                            processed_bytes=processed_bytes,
                            total_bytes=total_bytes,
                            message=f"Файл {index} из {total_files}: {arcname}",
                        )
                _emit(
                    progress,
                    stage="pack",
                    stage_title="Упаковка файлов в архив",
                    percent=progress_percent(),
                    current=index,
                    total=total_files,
                    processed_bytes=processed_bytes,
                    total_bytes=total_bytes,
                    message=f"Файл {index} из {total_files}: {arcname}",
                )
        _emit(
            progress,
            stage="finalize",
            stage_title="Завершение архива",
            percent=97,
            current=total_files,
            total=total_files,
            processed_bytes=total_bytes,
            total_bytes=total_bytes,
            message="Финализация ZIP-архива",
        )
        os.replace(tmp_path, output_path)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    _emit(
        progress,
        stage="finalize",
        stage_title="Завершение архива",
        percent=99,
        current=total_files,
        total=total_files,
        processed_bytes=total_bytes,
        total_bytes=total_bytes,
        message="Архив сохранён",
    )
    return {
        "path": str(output_path),
        "size": output_path.stat().st_size,
        "counts": manifest["counts"],
    }


# ---------------------------------------------------------------------------
# Импорт
# ---------------------------------------------------------------------------

def _require_int(value, field: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"Некорректное поле «{field}» в manifest.json")
    return value


def _require_str(value, field: str, *, allow_empty: bool = True) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Некорректное поле «{field}» в manifest.json")
    if not allow_empty and not value.strip():
        raise ValueError(f"Поле «{field}» в manifest.json не может быть пустым")
    return value


def _require_optional_int(value, field: str, minimum: int = 1) -> int | None:
    if value is None:
        return None
    return _require_int(value, field, minimum)


def _safe_stored_name(value, field: str) -> str:
    name = _require_str(value, field, allow_empty=False)
    if (
        "/" in name
        or "\\" in name
        or "\x00" in name
        or name.startswith(".")
        or name in (".", "..")
    ):
        raise ValueError(f"Недопустимое имя файла в поле «{field}»")
    return name


def _safe_member_name(name: str) -> bool:
    if not name or name.startswith("/") or "\\" in name or "\x00" in name:
        return False
    path = PurePosixPath(name)
    return all(part not in ("", ".", "..") for part in path.parts)


def _validate_manifest(manifest: dict, infos: dict[str, zipfile.ZipInfo]) -> dict:
    categories_raw = manifest.get("categories", [])
    articles_raw = manifest.get("articles", [])
    attachments_raw = manifest.get("attachments", [])
    links_raw = manifest.get("links", [])
    for key, value in (
        ("categories", categories_raw),
        ("articles", articles_raw),
        ("attachments", attachments_raw),
        ("links", links_raw),
    ):
        if not isinstance(value, list):
            raise ValueError(f"Поле «{key}» в manifest.json должно быть списком")

    categories: list[dict] = []
    cat_by_id: dict[int, dict] = {}
    for index, raw in enumerate(categories_raw):
        if not isinstance(raw, dict):
            raise ValueError(f"Повреждена запись раздела #{index}")
        cid = _require_int(raw.get("id"), f"categories[{index}].id", 1)
        if cid in cat_by_id:
            raise ValueError(f"Повторяющийся ID раздела: {cid}")
        name = store._clean_name(_require_str(raw.get("name"), f"categories[{index}].name"))
        parent_id = _require_optional_int(raw.get("parent_id"), f"categories[{index}].parent_id")
        position = _require_int(raw.get("position", 0), f"categories[{index}].position", 0)
        category = {"id": cid, "name": name, "parent_id": parent_id, "position": position}
        cat_by_id[cid] = category
        categories.append(category)
    for category in categories:
        parent_id = category["parent_id"]
        if parent_id is not None:
            if parent_id not in cat_by_id:
                raise ValueError(f"Раздел {category['id']} ссылается на несуществующий родительский раздел")
            if cat_by_id[parent_id]["parent_id"] is not None:
                raise ValueError("В архиве есть подразделы второго уровня — они не поддерживаются")

    articles: list[dict] = []
    article_by_id: dict[int, dict] = {}
    seen_hashes: set[str] = set()
    seen_stored: set[str] = set()
    for index, raw in enumerate(articles_raw):
        if not isinstance(raw, dict):
            raise ValueError(f"Повреждена запись материала #{index}")
        aid = _require_int(raw.get("id"), f"articles[{index}].id", 1)
        if aid in article_by_id:
            raise ValueError(f"Повторяющийся ID материала: {aid}")
        title = _require_str(raw.get("title"), f"articles[{index}].title", allow_empty=False).strip()
        if len(title) > 300:
            title = title[:299].rstrip() + "…"
        stored_name = _safe_stored_name(raw.get("stored_name"), f"articles[{index}].stored_name")
        file_hash = _require_str(raw.get("file_hash"), f"articles[{index}].file_hash", allow_empty=False).lower()
        if not re.fullmatch(r"[0-9a-f]{64}", file_hash):
            raise ValueError(f"Некорректный file_hash у материала {aid}")
        if file_hash in seen_hashes:
            raise ValueError(f"Повторяющийся file_hash у материала {aid}")
        if stored_name in seen_stored:
            raise ValueError(f"Повторяющееся stored_name у материала {aid}")
        seen_hashes.add(file_hash)
        seen_stored.add(stored_name)
        member = f"articles/{stored_name}"
        if member not in infos:
            raise ValueError(f"В архиве отсутствует файл материала: {member}")
        fmt = raw.get("format")
        if fmt not in ("html", "pdf", "image", "note"):
            raise ValueError(f"Неизвестный формат материала {aid}: {fmt!r}")
        category_id = _require_optional_int(raw.get("category_id"), f"articles[{index}].category_id")
        if category_id is not None and category_id not in cat_by_id:
            raise ValueError(f"Материал {aid} ссылается на несуществующий раздел {category_id}")
        source_url = raw.get("source_url")
        if source_url is not None:
            source_url = _require_str(source_url, f"articles[{index}].source_url")
        description = _require_str(raw.get("description", ""), f"articles[{index}].description")
        site = _require_str(raw.get("site", ""), f"articles[{index}].site")
        tags = _require_str(raw.get("tags", ""), f"articles[{index}].tags")
        text = _require_str(raw.get("text", ""), f"articles[{index}].text")
        note_content = _require_str(
            raw.get("note_content", ""), f"articles[{index}].note_content"
        )
        original_name = store.safe_filename(
            _require_str(raw.get("original_name", ""), f"articles[{index}].original_name")
        )
        saved_at = _require_str(raw.get("saved_at", ""), f"articles[{index}].saved_at") or store.now_iso()
        imported_at = _require_str(raw.get("imported_at", ""), f"articles[{index}].imported_at") or store.now_iso()
        article = {
            "id": aid,
            "title": title,
            "original_name": original_name,
            "stored_name": stored_name,
            "file_hash": file_hash,
            "format": fmt,
            "page_count": _require_int(raw.get("page_count", 0), f"articles[{index}].page_count", 0),
            "image_width": _require_int(raw.get("image_width", 0), f"articles[{index}].image_width", 0),
            "image_height": _require_int(raw.get("image_height", 0), f"articles[{index}].image_height", 0),
            "source_url": source_url,
            "site": site,
            "description": description,
            "saved_at": saved_at,
            "imported_at": imported_at,
            "category_id": category_id,
            "tags": tags,
            "text": text,
            "note_content": note_content,
            "text_length": _require_int(raw.get("text_length", len(text)), f"articles[{index}].text_length", 0),
        }
        article_by_id[aid] = article
        articles.append(article)

    attachments: list[dict] = []
    attachment_by_id: dict[int, dict] = {}
    seen_file_stored: set[str] = set()
    for index, raw in enumerate(attachments_raw):
        if not isinstance(raw, dict):
            raise ValueError(f"Повреждена запись вложения #{index}")
        fid = _require_int(raw.get("id"), f"attachments[{index}].id", 1)
        if fid in attachment_by_id:
            raise ValueError(f"Повторяющийся ID вложения: {fid}")
        aid = _require_int(raw.get("article_id"), f"attachments[{index}].article_id", 1)
        if aid not in article_by_id:
            raise ValueError(f"Вложение {fid} ссылается на несуществующий материал {aid}")
        stored_name = _safe_stored_name(raw.get("stored_name"), f"attachments[{index}].stored_name")
        if stored_name in seen_file_stored:
            raise ValueError(f"Повторяющееся имя файла вложения: {stored_name}")
        seen_file_stored.add(stored_name)
        member = f"files/{stored_name}"
        if member not in infos:
            raise ValueError(f"В архиве отсутствует файл вложения: {member}")
        attachment = {
            "id": fid,
            "article_id": aid,
            "original_name": store.safe_filename(
                _require_str(raw.get("original_name", ""), f"attachments[{index}].original_name")
            ),
            "stored_name": stored_name,
            "mime": _require_str(raw.get("mime", "application/octet-stream"), f"attachments[{index}].mime")
            or "application/octet-stream",
            "size": _require_int(raw.get("size", 0), f"attachments[{index}].size", 0),
            "uploaded_at": _require_str(raw.get("uploaded_at", ""), f"attachments[{index}].uploaded_at")
            or store.now_iso(),
        }
        attachment_by_id[fid] = attachment
        attachments.append(attachment)

    links: list[dict] = []
    link_ids: set[int] = set()
    valid_kinds = {"article", "video", "file", "web"}
    for index, raw in enumerate(links_raw):
        if not isinstance(raw, dict):
            raise ValueError(f"Повреждена запись ссылки #{index}")
        lid = _require_int(raw.get("id"), f"links[{index}].id", 1)
        if lid in link_ids:
            raise ValueError(f"Повторяющийся ID ссылки: {lid}")
        link_ids.add(lid)
        aid = _require_int(raw.get("article_id"), f"links[{index}].article_id", 1)
        if aid not in article_by_id:
            raise ValueError(f"Ссылка {lid} ссылается на несуществующий материал {aid}")
        kind = raw.get("kind")
        if kind not in valid_kinds:
            raise ValueError(f"Неизвестный тип ссылки {lid}: {kind!r}")
        target_id = _require_optional_int(raw.get("target_article_id"), f"links[{index}].target_article_id")
        file_id = _require_optional_int(raw.get("file_id"), f"links[{index}].file_id")
        if target_id is not None and target_id not in article_by_id:
            raise ValueError(f"Ссылка {lid} ссылается на несуществующий материал {target_id}")
        if file_id is not None and file_id not in attachment_by_id:
            raise ValueError(f"Ссылка {lid} ссылается на несуществующее вложение {file_id}")
        if kind == "article" and target_id is None:
            raise ValueError(f"Ссылка-статья {lid} не содержит target_article_id")
        if kind == "file" and file_id is None:
            raise ValueError(f"Ссылка-файл {lid} не содержит file_id")
        links.append(
            {
                "id": lid,
                "article_id": aid,
                "kind": kind,
                "title": _require_str(raw.get("title", ""), f"links[{index}].title"),
                "url": _require_str(raw.get("url", ""), f"links[{index}].url"),
                "target_article_id": target_id,
                "file_id": file_id,
                "created_at": _require_str(raw.get("created_at", ""), f"links[{index}].created_at")
                or store.now_iso(),
            }
        )

    return {
        "categories": categories,
        "articles": articles,
        "attachments": attachments,
        "links": links,
    }


def _copy_member(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    destination: Path,
    hasher=None,
    on_chunk=None,
) -> int:
    destination.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with archive.open(info) as source, open(destination, "wb") as target:
        while True:
            chunk = source.read(_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_MEMBER_BYTES:
                raise ValueError(f"Файл {info.filename} слишком большой")
            target.write(chunk)
            if hasher is not None:
                hasher.update(chunk)
            if on_chunk is not None:
                on_chunk(len(chunk))
    return total


def import_archive(data_dir: Path, zip_path: Path, progress=None) -> dict:
    data_dir = Path(data_dir)
    zip_path = Path(zip_path)
    if not zip_path.is_file():
        raise FileNotFoundError(f"Архив не найден: {zip_path}")

    _emit(
        progress,
        stage="validate",
        stage_title="Проверка архива",
        percent=0,
        current=None,
        total=None,
        processed_bytes=None,
        total_bytes=None,
        message="Чтение manifest.json",
    )
    try:
        archive_context = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile as exc:
        raise ValueError("Файл не является ZIP-архивом") from exc
    with archive_context as archive:
        infos: dict[str, zipfile.ZipInfo] = {}
        for info in archive.infolist():
            if info.is_dir():
                continue
            if not _safe_member_name(info.filename):
                raise ValueError("Архив содержит недопустимый путь")
            if info.filename in infos:
                raise ValueError(f"В архиве повторяется файл: {info.filename}")
            infos[info.filename] = info
        manifest_info = infos.get(MANIFEST_NAME)
        if manifest_info is None:
            raise ValueError("В архиве нет manifest.json — это не архив базы знаний")
        if manifest_info.file_size > MAX_MANIFEST_BYTES:
            raise ValueError("manifest.json слишком большой")
        try:
            manifest = json.loads(archive.read(manifest_info).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Не удалось прочитать manifest.json") from exc
        if not isinstance(manifest, dict):
            raise ValueError("manifest.json повреждён")
        if manifest.get("format") != ARCHIVE_FORMAT:
            raise ValueError("Неизвестный формат архива")
        if manifest.get("version") != ARCHIVE_VERSION:
            raise ValueError(
                f"Неподдерживаемая версия архива: {manifest.get('version')!r}"
            )

        data = _validate_manifest(manifest, infos)
        total_size = sum(
            infos[f"articles/{a['stored_name']}"].file_size for a in data["articles"]
        ) + sum(
            infos[f"files/{f['stored_name']}"].file_size for f in data["attachments"]
        )
        if total_size > MAX_TOTAL_BYTES:
            raise ValueError("Содержимое архива слишком большое")

        total_files = len(data["articles"]) + len(data["attachments"])
        processed_bytes = 0
        files_done = 0
        _emit(
            progress,
            stage="extract",
            stage_title="Распаковка и проверка SHA-256",
            percent=5,
            current=0,
            total=total_files,
            processed_bytes=0,
            total_bytes=total_size,
            message="Подготовка к распаковке файлов",
        )

        def extract_emit(message: str, current_done: int) -> None:
            if total_size > 0:
                pct = min(55, 5 + int(50 * processed_bytes / total_size))
            else:
                pct = 55
            _emit(
                progress,
                stage="extract",
                stage_title="Распаковка и проверка SHA-256",
                percent=pct,
                current=current_done,
                total=total_files,
                processed_bytes=processed_bytes,
                total_bytes=total_size,
                message=message,
            )

        def make_on_chunk(label: str, current_done: int):
            def on_chunk(chunk_size: int) -> None:
                nonlocal processed_bytes
                processed_bytes += chunk_size
                extract_emit(
                    f"Файл {current_done + 1} из {total_files}: {label}", current_done
                )

            return on_chunk

        parent = data_dir.parent
        parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".kb-import-", dir=str(parent)))
        try:
            articles_dir = staging / "articles"
            files_dir = staging / "files"
            articles_dir.mkdir(parents=True, exist_ok=True)
            files_dir.mkdir(parents=True, exist_ok=True)

            if total_files == 0:
                extract_emit("Файлов для распаковки нет", 0)

            for article in data["articles"]:
                member = f"articles/{article['stored_name']}"
                destination = articles_dir / article["stored_name"]
                hasher = hashlib.sha256()
                size = _copy_member(
                    archive,
                    infos[member],
                    destination,
                    hasher,
                    on_chunk=make_on_chunk(member, files_done),
                )
                if hasher.hexdigest().lower() != article["file_hash"]:
                    raise ValueError(
                        f"Файл материала {article['stored_name']} повреждён: не совпадает SHA-256"
                    )
                article["file_size"] = size
                files_done += 1
                extract_emit(f"Файл {files_done} из {total_files}: {member}", files_done)

            for attachment in data["attachments"]:
                member = f"files/{attachment['stored_name']}"
                destination = files_dir / attachment["stored_name"]
                size = _copy_member(
                    archive,
                    infos[member],
                    destination,
                    on_chunk=make_on_chunk(member, files_done),
                )
                attachment["size"] = size
                files_done += 1
                extract_emit(f"Файл {files_done} из {total_files}: {member}", files_done)

            total_articles = len(data["articles"])
            _emit(
                progress,
                stage="build",
                stage_title="Сборка базы и поискового индекса",
                percent=56,
                current=0,
                total=total_articles,
                processed_bytes=None,
                total_bytes=None,
                message="Создание структуры базы данных",
            )

            db_path = staging / "kb.sqlite3"
            conn = store.connect(db_path)
            try:
                store.init_db(conn)
                with conn:
                    top_categories = [c for c in data["categories"] if c["parent_id"] is None]
                    sub_categories = [c for c in data["categories"] if c["parent_id"] is not None]
                    for category in top_categories + sub_categories:
                        conn.execute(
                            "INSERT INTO categories (id, name, parent_id, position) VALUES (?, ?, ?, ?)",
                            (
                                category["id"],
                                category["name"],
                                category["parent_id"],
                                category["position"],
                            ),
                        )
                    for article_index, article in enumerate(data["articles"], 1):
                        conn.execute(
                            """
                            INSERT INTO articles
                                (id, file_hash, stored_name, original_name, title, source_url, site,
                                 description, saved_at, imported_at, file_size, format, page_count,
                                 image_width, image_height, category_id, tags, text, text_length,
                                 note_content)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                article["id"],
                                article["file_hash"],
                                article["stored_name"],
                                article["original_name"],
                                article["title"],
                                article["source_url"],
                                article["site"],
                                article["description"],
                                article["saved_at"],
                                article["imported_at"],
                                article["file_size"],
                                article["format"],
                                article["page_count"],
                                article["image_width"],
                                article["image_height"],
                                article["category_id"],
                                article["tags"],
                                article["text"],
                                len(article["text"]),
                                article["note_content"],
                            ),
                        )
                        index_article(
                            conn,
                            article["id"],
                            article["title"],
                            article["text"],
                            article["tags"],
                        )
                        pct = 56 + int(36 * article_index / max(1, total_articles))
                        _emit(
                            progress,
                            stage="build",
                            stage_title="Сборка базы и поискового индекса",
                            percent=min(92, pct),
                            current=article_index,
                            total=total_articles,
                            processed_bytes=None,
                            total_bytes=None,
                            message=f"Индексация материалов: {article_index} из {total_articles}",
                        )
                    for attachment in data["attachments"]:
                        conn.execute(
                            """
                            INSERT INTO files
                                (id, article_id, original_name, stored_name, mime, size, uploaded_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                attachment["id"],
                                attachment["article_id"],
                                attachment["original_name"],
                                attachment["stored_name"],
                                attachment["mime"],
                                attachment["size"],
                                attachment["uploaded_at"],
                            ),
                        )
                    for link in data["links"]:
                        conn.execute(
                            """
                            INSERT INTO links
                                (id, article_id, kind, title, url, target_article_id, file_id, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                link["id"],
                                link["article_id"],
                                link["kind"],
                                link["title"],
                                link["url"],
                                link["target_article_id"],
                                link["file_id"],
                                link["created_at"],
                            ),
                        )
                _emit(
                    progress,
                    stage="swap",
                    stage_title="Замена текущей базы",
                    percent=95,
                    current=None,
                    total=None,
                    processed_bytes=None,
                    total_bytes=None,
                    message="Сохранение базы данных",
                )
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                conn.execute("PRAGMA journal_mode = DELETE").fetchone()
                conn.commit()
            finally:
                conn.close()
            for suffix in ("-wal", "-shm", "-journal"):
                try:
                    (staging / f"kb.sqlite3{suffix}").unlink()
                except FileNotFoundError:
                    pass

            backup = parent / f".kb-backup-{uuid.uuid4().hex}"
            existed = data_dir.exists()
            if existed:
                os.replace(data_dir, backup)
            try:
                os.replace(staging, data_dir)
            except Exception:
                if existed:
                    os.replace(backup, data_dir)
                raise
            staging = None  # type: ignore[assignment]
            if existed:
                shutil.rmtree(backup, ignore_errors=True)
            _emit(
                progress,
                stage="swap",
                stage_title="Замена текущей базы",
                percent=99,
                current=None,
                total=None,
                processed_bytes=None,
                total_bytes=None,
                message="База заменена, завершение",
            )
        finally:
            if staging is not None:
                shutil.rmtree(staging, ignore_errors=True)

    return {
        "categories": len(data["categories"]),
        "articles": len(data["articles"]),
        "attachments": len(data["attachments"]),
        "links": len(data["links"]),
    }
