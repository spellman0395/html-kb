"""Извлечение метаданных и текста из PDF.

Если в системе есть poppler-utils, используются ``pdfinfo`` и ``pdftotext``.
Если их нет (например, в автономной сборке AppImage), применяется встроенный
чистый Python-движок pypdf, поэтому внешние зависимости не обязательны.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

MAX_TEXT_LENGTH = 2_000_000
MAX_TITLE_LENGTH = 300
MAX_DESCRIPTION_LENGTH = 500
TOOL_TIMEOUT = 90

_SKIP_TITLE_VALUES = {"untitled", "document", "unknown", "none", "без названия"}


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C.UTF-8"
    env["LANG"] = "C.UTF-8"
    return env


def _run_tool(args: list[str], timeout: int = TOOL_TIMEOUT) -> str | None:
    """Запускает утилиту и возвращает stdout как UTF-8 или None при ошибке."""
    executable = shutil.which(args[0])
    if not executable:
        return None
    try:
        result = subprocess.run(
            [executable, *args[1:]],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            env=_subprocess_env(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", "replace")


def _clean_meta(value: str) -> str:
    value = re.sub(r"\s+", " ", (value or "").replace("\xa0", " ")).strip()
    return value


def _clean_text(text: str) -> str:
    lines: list[str] = []
    for raw_line in text.replace("\r", "\n").replace("\f", "\n").split("\n"):
        line = re.sub(r"[ \t\f\v]+", " ", raw_line.replace("\xa0", " ")).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _parse_info(raw: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    for line in raw.splitlines():
        match = re.match(r"^([A-Za-z][A-Za-z ]*?):\s*(.*)$", line)
        if not match:
            continue
        key = match.group(1).strip().lower().replace(" ", "_")
        value = match.group(2).strip()
        if key and key not in meta:
            meta[key] = value
    return meta


def _title_from_text(text: str) -> str:
    for line in text.split("\n")[:12]:
        value = line.strip()
        if len(value) < 3:
            continue
        if re.fullmatch(r"[\d\s./-]+", value):
            continue
        if len(value) > 160:
            value = value[:159].rstrip() + "…"
        return value
    return ""


def _normalize_created_date(value: str) -> str | None:
    """Превращает дату создания PDF из pdfinfo в YYYY-MM-DD, если получилось."""
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", value or "")
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return None


def has_poppler() -> bool:
    return bool(shutil.which("pdfinfo") and shutil.which("pdftotext"))


def _normalize_pypdf_date(value: object) -> str | None:
    raw = str(value or "")
    match = re.search(r"(\d{4})(\d{2})(\d{2})", raw)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return None


def _extract_pypdf(path: Path) -> dict | None:
    """Резервное извлечение метаданных и текста чистым Python (pypdf)."""
    try:
        from pypdf import PdfReader
    except Exception:
        return None
    try:
        reader = PdfReader(str(path))
        if getattr(reader, "is_encrypted", False):
            try:
                reader.decrypt("")
            except Exception:
                pass
        info = reader.metadata or {}
        def meta_value(key: str) -> str:
            try:
                value = info.get(key, "")
            except Exception:
                value = ""
            return _clean_meta(str(value or ""))

        text_parts: list[str] = []
        total = 0
        try:
            pages_list = list(reader.pages)
        except Exception:
            pages_list = []
        pages = len(pages_list)
        for page in pages_list:
            try:
                page_text = page.extract_text() or ""
            except Exception:
                page_text = ""
            if page_text:
                text_parts.append(page_text)
                total += len(page_text)
                if total >= MAX_TEXT_LENGTH:
                    break
        text = _clean_text("\n\f\n".join(text_parts))
        if len(text) > MAX_TEXT_LENGTH:
            text = text[:MAX_TEXT_LENGTH]
        return {
            "title": meta_value("/Title") or meta_value("title"),
            "description": meta_value("/Subject") or meta_value("subject"),
            "author": meta_value("/Author") or meta_value("author"),
            "created": _normalize_pypdf_date(
                info.get("/CreationDate") or info.get("creationDate")
                if hasattr(info, "get")
                else ""
            ),
            "pages": pages,
            "text": text,
        }
    except Exception:
        return None


def extract_pdf(path: Path, original_name: str = "") -> dict:
    """Извлекает заголовок, описание, текст и число страниц PDF."""
    path = Path(path)
    meta: dict[str, str] = {}
    info_raw = _run_tool(
        ["pdfinfo", "-enc", "UTF-8", "-isodates", "-upw", "", str(path)]
    )
    if info_raw:
        meta = _parse_info(info_raw)

    text_raw = _run_tool(
        [
            "pdftotext",
            "-layout",
            "-enc",
            "UTF-8",
            "-q",
            "-upw",
            "",
            str(path),
            "-",
        ]
    )
    text = _clean_text(text_raw or "")
    fallback: dict | None = None
    if not info_raw or not text_raw:
        fallback = _extract_pypdf(path)
        if fallback:
            if not meta.get("title") and fallback.get("title"):
                meta["title"] = str(fallback.get("title") or "")
            if not meta.get("subject") and fallback.get("description"):
                meta["subject"] = str(fallback.get("description") or "")
            if not meta.get("author") and fallback.get("author"):
                meta["author"] = str(fallback.get("author") or "")
            if not meta.get("creationdate") and fallback.get("created"):
                meta["creationdate"] = str(fallback.get("created") or "")
            if not meta.get("pages") and fallback.get("pages"):
                meta["pages"] = str(fallback.get("pages") or 0)
            if not text and fallback.get("text"):
                text = str(fallback.get("text") or "")
    if len(text) > MAX_TEXT_LENGTH:
        text = text[:MAX_TEXT_LENGTH]

    pages = 0
    try:
        pages = max(0, int(meta.get("pages", "0")))
    except ValueError:
        pages = 0

    title = _clean_meta(meta.get("title", ""))
    if title.casefold() in _SKIP_TITLE_VALUES:
        title = ""
    if not title:
        title = _title_from_text(text)
    if not title:
        title = Path(original_name or getattr(path, "name", "PDF")).stem
    title = title.strip() or "PDF-документ"
    if len(title) > MAX_TITLE_LENGTH:
        title = title[: MAX_TITLE_LENGTH - 1].rstrip() + "…"

    description = _clean_meta(meta.get("subject", ""))
    if not description and text:
        description = _clean_meta(text[:MAX_DESCRIPTION_LENGTH])
        if len(text) > MAX_DESCRIPTION_LENGTH and len(description) >= MAX_DESCRIPTION_LENGTH:
            description = description[: MAX_DESCRIPTION_LENGTH - 1].rstrip() + "…"
    if len(description) > MAX_DESCRIPTION_LENGTH:
        description = description[: MAX_DESCRIPTION_LENGTH - 1].rstrip() + "…"

    return {
        "title": title,
        "description": description,
        "text": text,
        "pages": pages,
        "author": _clean_meta(meta.get("author", "")),
        "created": _normalize_created_date(meta.get("creationdate", "")),
    }
