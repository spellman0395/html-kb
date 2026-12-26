"""Токенизация и стемминг для полнотекстового поиска.

Используется Snowball-стеммер для русского и английского языков
(вендорная копия библиотеки snowballstemmer, BSD-3-Clause).
"""
from __future__ import annotations

import re
import threading

from .vendor.snowball.english_stemmer import EnglishStemmer
from .vendor.snowball.russian_stemmer import RussianStemmer

TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_CYRILLIC_RE = re.compile(r"[а-яё]", re.IGNORECASE)
_local = threading.local()


def _ru() -> RussianStemmer:
    stemmer = getattr(_local, "ru", None)
    if stemmer is None:
        stemmer = RussianStemmer()
        _local.ru = stemmer
    return stemmer


def _en() -> EnglishStemmer:
    stemmer = getattr(_local, "en", None)
    if stemmer is None:
        stemmer = EnglishStemmer()
        _local.en = stemmer
    return stemmer


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text or "")


def stem_token(token: str) -> str:
    """Стеммит одно слово; для прочих языков возвращает нижний регистр."""
    word = (token or "").lower()
    if not word:
        return ""
    try:
        if _CYRILLIC_RE.search(word):
            return _ru().stemWord(word) or word
        if word.isascii() and word.isalpha():
            return _en().stemWord(word) or word
    except Exception:
        return word
    return word


def stem_text(text: str) -> str:
    return " ".join(stem_token(token) for token in tokenize(text))


def stems_for_query(query: str) -> list[str]:
    """Уникальные стеммы слов запроса в исходном порядке."""
    result: list[str] = []
    for token in tokenize(query):
        stem = stem_token(token)
        if stem and stem not in result:
            result.append(stem)
    return result
