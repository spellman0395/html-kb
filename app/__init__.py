"""Локальная база знаний для сохранённых HTML-страниц.

В app/vendor лежат чистые Python-зависимости (pypdf, jeepney, snowball),
чтобы приложение работало без установки pip-пакетов.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_vendor_dir = str(_Path(__file__).resolve().parent / "vendor")
if _vendor_dir not in _sys.path:
    _sys.path.append(_vendor_dir)
