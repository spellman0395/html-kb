"""Пользовательские настройки приложения (порт, сеть, тема, цвета разделов)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

DEFAULT_PORT = 8765
DEFAULT_THEME = "light"
THEMES = ("light", "dark")
DEFAULT_LANGUAGE = "en"
LANGUAGES = ("ru", "en")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def config_path() -> Path:
    env = os.environ.get("KB_CONFIG")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / "html-kb" / "settings.json"


def default_settings() -> dict:
    return {
        "port": DEFAULT_PORT,
        "lan": False,
        "theme": DEFAULT_THEME,
        "language": DEFAULT_LANGUAGE,
        "section_colors": {},
        "data_dir": "",
    }


def _valid_port(raw) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.strip().isdigit():
        value = int(raw.strip())
    else:
        return None
    return value if 1 <= value <= 65535 else None


def _clean_colors(raw) -> dict[str, str]:
    result: dict[str, str] = {}
    if not isinstance(raw, dict):
        return result
    for key, value in raw.items():
        key_str = str(key).strip()
        if key_str != "none" and not key_str.isdigit():
            continue
        if isinstance(value, str) and COLOR_RE.fullmatch(value.strip()):
            result[key_str] = value.strip().lower()
    return result


def load_settings() -> dict:
    result = default_settings()
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if isinstance(data, dict):
        port = _valid_port(data.get("port"))
        if port is not None:
            result["port"] = port
        result["lan"] = bool(data.get("lan", False))
        theme = str(data.get("theme", DEFAULT_THEME)).strip().lower()
        if theme in THEMES:
            result["theme"] = theme
        language = str(data.get("language", DEFAULT_LANGUAGE)).strip().lower()
        if language in LANGUAGES:
            result["language"] = language
        result["section_colors"] = _clean_colors(data.get("section_colors"))
        raw_data_dir = data.get("data_dir", "")
        if isinstance(raw_data_dir, str):
            result["data_dir"] = raw_data_dir.strip()
    return result


def _write_settings(data: dict) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def save_settings(port: int, lan: bool) -> None:
    """Обновляет только порт и режим сети, сохраняя тему и цвета разделов."""
    current = load_settings()
    current["port"] = int(port)
    current["lan"] = bool(lan)
    _write_settings(current)


def save_appearance(
    theme: str, section_colors: dict, language: str | None = None
) -> None:
    theme = str(theme or "").strip().lower()
    if theme not in THEMES:
        raise ValueError("Неизвестная тема оформления")
    current = load_settings()
    if language is not None:
        language = str(language).strip().lower()
        if language not in LANGUAGES:
            raise ValueError("Неизвестный язык интерфейса")
        current["language"] = language
    current["theme"] = theme
    current["section_colors"] = _clean_colors(section_colors)
    _write_settings(current)


def current_theme() -> str:
    return load_settings()["theme"]


def current_language() -> str:
    return load_settings()["language"]


def save_data_dir(path: str) -> None:
    """Сохраняет путь к папке с базой данных (пустая строка — путь по умолчанию)."""
    current = load_settings()
    current["data_dir"] = str(path or "").strip()
    _write_settings(current)
