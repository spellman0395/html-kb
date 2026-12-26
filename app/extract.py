"""Извлечение метаданных и текста из сохранённых HTML-страниц.

Используется только стандартная библиотека, чтобы приложение работало
на Debian без установки дополнительных пакетов.
"""
from __future__ import annotations

import codecs
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

# Теги, текст внутри которых не является содержимым статьи.
SKIP_TAGS = {
    "script", "style", "noscript", "template", "svg", "canvas",
    "iframe", "object", "embed", "audio", "video",
}

# Блочные теги: добавляем перевод строки, чтобы абзацы не слипались.
BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl",
    "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2",
    "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p",
    "pre", "section", "table", "tbody", "td", "tfoot", "th", "thead", "tr",
    "ul",
}

META_URL_KEYS = ("og:url", "twitter:url", "original-url", "singlefile-url")
META_TITLE_KEYS = ("og:title", "twitter:title")
META_DESCRIPTION_KEYS = ("description", "og:description", "twitter:description")

MAX_TEXT_LENGTH = 2_000_000
MAX_TITLE_LENGTH = 300
MAX_DESCRIPTION_LENGTH = 500

_SAVED_FROM_RE = re.compile(
    r"saved\s+from\s+url\s*=\s*\(?\s*['\"]?(https?://[^'\"\)\s>]+)",
    re.IGNORECASE,
)


def decode_html(raw: bytes) -> str:
    """Декодирует HTML: UTF-8, затем charset из meta, затем cp1251."""
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8):].decode("utf-8", "replace")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass

    head = raw[:16384].decode("latin-1", "ignore")
    candidates: list[str] = []
    m = re.search(r"charset\s*=\s*[\"']?\s*([A-Za-z0-9_\-]+)", head, re.IGNORECASE)
    if m:
        candidates.append(m.group(1))
    candidates.extend(["cp1251", "windows-1251", "latin-1"])

    for enc in candidates:
        try:
            codecs.lookup(enc)
        except LookupError:
            continue
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            return raw.decode(enc, "replace")
    return raw.decode("utf-8", "replace")


def _clean_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\xa0", " ")).strip()


def _clean_url(value: str | None, base: str | None = None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if not value:
        return None
    if base:
        try:
            value = urljoin(base, value)
        except ValueError:
            return None
    if value.startswith("//"):
        value = "https:" + value
    parsed = urlparse(value)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return value
    return None


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_chunks: list[str] = []
        self.h1_chunks: list[str] = []
        self.body_chunks: list[str] = []
        self.meta: dict[str, str] = {}
        self.canonical: str | None = None
        self.base_href: str | None = None
        self._in_title = 0
        self._in_h1 = 0
        self._in_head = 0
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr = {k.lower(): (v or "") for k, v in attrs}

        if tag == "head":
            self._in_head += 1
        elif tag == "title":
            self._in_title += 1
        elif tag == "h1":
            self._in_h1 += 1

        if tag in SKIP_TAGS:
            self._skip += 1
            return

        if tag == "meta":
            key = (attr.get("property") or attr.get("name") or "").strip().lower()
            content = attr.get("content")
            if key and content is not None and key not in self.meta:
                self.meta[key] = content.strip()
        elif tag == "link":
            rel = attr.get("rel", "").lower().split()
            href = attr.get("href")
            if "canonical" in rel and href and not self.canonical:
                self.canonical = href.strip()
        elif tag == "base":
            href = attr.get("href")
            if href and not self.base_href:
                self.base_href = href.strip()

        if tag in BLOCK_TAGS and self._skip == 0 and self._in_head == 0:
            self.body_chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in SKIP_TAGS and self._skip > 0:
            self._skip -= 1
        if tag == "title" and self._in_title > 0:
            self._in_title -= 1
        elif tag == "h1" and self._in_h1 > 0:
            self._in_h1 -= 1
        elif tag == "head" and self._in_head > 0:
            self._in_head -= 1

        if tag in BLOCK_TAGS and self._skip == 0 and self._in_head == 0:
            self.body_chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_chunks.append(data)
            return
        if self._in_h1 and self._skip == 0:
            self.h1_chunks.append(data)
        if self._skip == 0 and self._in_head == 0:
            self.body_chunks.append(data)


def _clean_text(chunks: list[str]) -> str:
    raw = "".join(chunks).replace("\xa0", " ").replace("\r", "\n")
    lines: list[str] = []
    for line in raw.split("\n"):
        line = re.sub(r"[ \t\f\v]+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def extract_html(raw: bytes) -> dict:
    """Возвращает словарь: title, source_url, site, description, text."""
    html = decode_html(raw)
    parser = _Extractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        # Даже частично разобранный документ лучше, чем ничего.
        pass

    base = _clean_url(parser.base_href)
    meta = parser.meta

    title = ""
    for key in META_TITLE_KEYS:
        title = _clean_spaces(meta.get(key, ""))
        if title:
            break
    if not title:
        title = _clean_spaces("".join(parser.title_chunks))
    if not title:
        title = _clean_spaces(" ".join(parser.h1_chunks))
    if len(title) > MAX_TITLE_LENGTH:
        title = title[: MAX_TITLE_LENGTH - 1].rstrip() + "…"

    description = ""
    for key in META_DESCRIPTION_KEYS:
        description = _clean_spaces(meta.get(key, ""))
        if description:
            break
    if len(description) > MAX_DESCRIPTION_LENGTH:
        description = description[: MAX_DESCRIPTION_LENGTH - 1].rstrip() + "…"

    source_url = _clean_url(parser.canonical, base)
    if not source_url:
        for key in META_URL_KEYS:
            source_url = _clean_url(meta.get(key), base)
            if source_url:
                break
    if not source_url:
        source_url = base
    if not source_url:
        m = _SAVED_FROM_RE.search(html[:8192])
        if m:
            source_url = _clean_url(m.group(1))

    site = ""
    site_name = _clean_spaces(meta.get("og:site_name", ""))
    if source_url:
        host = (urlparse(source_url).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        site = host
    if not site:
        site = site_name

    text = _clean_text(parser.body_chunks)
    if not text:
        text = description or title
    if len(text) > MAX_TEXT_LENGTH:
        text = text[:MAX_TEXT_LENGTH]

    return {
        "title": title,
        "source_url": source_url,
        "site": site,
        "description": description,
        "text": text,
    }
