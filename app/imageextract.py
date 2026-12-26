"""Определение и разбор метаданных изображений JPEG и PNG.

Используется только стандартная библиотека: формат определяется по
сигнатуре, размеры читаются из заголовков PNG (IHDR) и JPEG (SOF).
"""
from __future__ import annotations

import struct
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}

# Маркеры SOF (Start Of Frame) в JPEG.
_JPEG_SOF_MARKERS = {
    0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
    0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
}


def detect_image(raw: bytes) -> str | None:
    """Возвращает 'png', 'jpeg' или None по сигнатуре файла."""
    if raw.startswith(PNG_SIGNATURE):
        return "png"
    if raw.startswith(JPEG_SIGNATURE):
        return "jpeg"
    return None


def _png_dimensions(raw: bytes) -> tuple[int, int]:
    # Сигнатура (8) + длина (4) + 'IHDR' (4) + width (4) + height (4)
    if len(raw) >= 24 and raw[12:16] == b"IHDR":
        width, height = struct.unpack(">II", raw[16:24])
        return int(width), int(height)
    return 0, 0


def _jpeg_dimensions(raw: bytes) -> tuple[int, int]:
    size = len(raw)
    i = 2
    while i + 1 < size:
        if raw[i] != 0xFF:
            i += 1
            continue
        while i < size and raw[i] == 0xFF:
            i += 1
        if i >= size:
            break
        marker = raw[i]
        i += 1
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            continue
        if i + 1 >= size:
            break
        segment_length = (raw[i] << 8) | raw[i + 1]
        if segment_length < 2:
            break
        if marker in _JPEG_SOF_MARKERS:
            # length(2) + precision(1) + height(2) + width(2)
            if i + 7 <= size:
                height = (raw[i + 3] << 8) | raw[i + 4]
                width = (raw[i + 5] << 8) | raw[i + 6]
                return int(width), int(height)
            return 0, 0
        i += segment_length
    return 0, 0


def extract_image(raw: bytes, original_name: str = "") -> dict:
    """Возвращает метаданные изображения: kind, ext, mime, label, width, height, title."""
    kind = detect_image(raw)
    if kind == "png":
        ext, mime, label = ".png", "image/png", "PNG"
        width, height = _png_dimensions(raw)
    elif kind == "jpeg":
        ext, mime, label = ".jpg", "image/jpeg", "JPG"
        width, height = _jpeg_dimensions(raw)
    else:
        raise ValueError("Файл не является изображением JPEG или PNG")

    title = Path(original_name or "").stem.strip() or "Изображение"
    return {
        "kind": kind,
        "ext": ext,
        "mime": mime,
        "label": label,
        "width": width,
        "height": height,
        "title": title,
    }
