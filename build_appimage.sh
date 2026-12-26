#!/usr/bin/env bash
# Сборка HTML-KB в AppImage.
#
# Использование:
#   ./build_appimage.sh
#   OUTPUT_DIR=/path/to/dist ./build_appimage.sh
#   APPIMAGETOOL=/usr/bin/appimagetool ./build_appimage.sh
#
# В AppImage попадает только код и статические файлы приложения.
# База данных (разделы, статьи, теги, вложения) в сборку НЕ включается:
# при запуске AppImage она создаётся/хранится вне приложения, в
#   ${XDG_DATA_HOME:-~/.local/share}/html-kb/kb.sqlite3
# (переопределяется переменной KB_DATA или ключом --data).
set -euo pipefail

ROOT="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="html-kb"
VERSION="${VERSION:-1.0.0}"

case "$(uname -m)" in
  x86_64|amd64)  APPIMAGE_ARCH="x86_64" ;;
  aarch64|arm64) APPIMAGE_ARCH="aarch64" ;;
  *) echo "Ошибка: неподдерживаемая архитектура $(uname -m)" >&2; exit 1 ;;
esac

OUTPUT_DIR="${OUTPUT_DIR:-$ROOT/dist}"
OUTPUT="${OUTPUT:-$OUTPUT_DIR/${APP_ID}-${APPIMAGE_ARCH}.AppImage}"
BUILD_ROOT="${BUILD_ROOT:-$ROOT/build/appimage}"
APPDIR="$BUILD_ROOT/${APP_ID}.AppDir"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/html-kb-build"

log() { printf '[build_appimage] %s\n' "$*" >&2; }
die() { printf '[build_appimage] Ошибка: %s\n' "$*" >&2; exit 1; }

command -v tar >/dev/null 2>&1 || die "нужен tar"

# Встроенный переносимый Python (python-build-standalone): интерпретатор и
# стандартная библиотека едут внутри AppImage, системный python3 не нужен.
PYTHON_VERSION="${PYTHON_VERSION:-3.12.16}"
PYTHON_RELEASE="${PYTHON_RELEASE:-20261215}"
case "$APPIMAGE_ARCH" in
  x86_64)  PYTHON_TRIPLE="x86_64-unknown-linux-gnu" ;;
  aarch64) PYTHON_TRIPLE="aarch64-unknown-linux-gnu" ;;
  *) die "нет сборки Python для архитектуры $APPIMAGE_ARCH" ;;
esac
PYTHON_ASSET="cpython-${PYTHON_VERSION}+${PYTHON_RELEASE}-${PYTHON_TRIPLE}-install_only_stripped.tar.gz"
PYTHON_URL="${PYTHON_URL:-https://github.com/astral-sh/python-build-standalone/releases/download/${PYTHON_RELEASE}/cpython-${PYTHON_VERSION}%2B${PYTHON_RELEASE}-${PYTHON_TRIPLE}-install_only_stripped.tar.gz}"

download_file() {
  local url="$1" dest="$2" label="$3"
  local tmp="${dest}.download.$$"
  log "Скачивание ${label}…"
  if command -v curl >/dev/null 2>&1; then
    curl -fL --retry 3 --connect-timeout 20 -o "$tmp" "$url" || { rm -f "$tmp"; die "не удалось скачать ${label}: $url"; }
  elif command -v wget >/dev/null 2>&1; then
    wget -O "$tmp" "$url" || { rm -f "$tmp"; die "не удалось скачать ${label}: $url"; }
  else
    die "нужен curl или wget, чтобы скачать ${label}"
  fi
  [ -s "$tmp" ] || { rm -f "$tmp"; die "скачанный ${label} пуст"; }
  mv -f "$tmp" "$dest"
}

# --- Поиск или загрузка appimagetool ---------------------------------------
find_appimagetool() {
  if [ -n "${APPIMAGETOOL:-}" ]; then
    [ -x "$APPIMAGETOOL" ] || die "APPIMAGETOOL=$APPIMAGETOOL не исполняемый файл"
    printf '%s\n' "$APPIMAGETOOL"
    return 0
  fi
  if command -v appimagetool >/dev/null 2>&1; then
    command -v appimagetool
    return 0
  fi
  local cached="$CACHE_DIR/appimagetool-${APPIMAGE_ARCH}.AppImage"
  if [ -x "$cached" ]; then
    printf '%s\n' "$cached"
    return 0
  fi
  local url="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${APPIMAGE_ARCH}.AppImage"
  mkdir -p "$CACHE_DIR"
  download_file "$url" "$cached" "appimagetool ($APPIMAGE_ARCH)"
  chmod +x "$cached"
  printf '%s\n' "$cached"
}

TOOL="$(find_appimagetool)"
log "appimagetool: $TOOL"

# --- Сборка AppDir ----------------------------------------------------------
log "Подготовка AppDir: $APPDIR"
rm -rf "$BUILD_ROOT"
mkdir -p "$APPDIR/usr/share/${APP_ID}/app" \
         "$APPDIR/usr/bin" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps" \
         "$APPDIR/usr/share/icons/hicolor/128x128/apps" \
         "$APPDIR/usr/share/doc/${APP_ID}" \
         "$APPDIR/usr/python"

# --- Встроенный Python ------------------------------------------------------
mkdir -p "$CACHE_DIR"
PYTHON_TARBALL="$CACHE_DIR/${PYTHON_ASSET%.tar.gz}.tar.gz"
if [ ! -s "$PYTHON_TARBALL" ]; then
  download_file "$PYTHON_URL" "$PYTHON_TARBALL" "Python ${PYTHON_VERSION} (${PYTHON_TRIPLE})"
fi
log "Распаковка встроенного Python ${PYTHON_VERSION}…"
tar -xzf "$PYTHON_TARBALL" -C "$APPDIR/usr/python" --strip-components=1
PY_HOME="$APPDIR/usr/python"
PY_STDLIB_NAME="$(basename "$(find "$PY_HOME/lib" -maxdepth 1 -type d -name 'python3.*' | head -n 1)")"
PY_STDLIB="$PY_HOME/lib/$PY_STDLIB_NAME"
# Убираем ненужное для приложения: заголовки, Tk/Tcl, pip, тесты, документацию.
rm -rf "$PY_HOME/include" "$PY_HOME/share" "$PY_HOME/lib/pkgconfig" \
       "$PY_HOME/lib"/tcl* "$PY_HOME/lib"/tk* "$PY_HOME/lib"/itcl* "$PY_HOME/lib"/thread* \
       "$PY_HOME/lib"/libpython* "$PY_HOME/lib"/libtcl* "$PY_HOME/lib"/libtk* \
       "$PY_STDLIB"/tkinter "$PY_STDLIB"/idlelib "$PY_STDLIB"/ensurepip \
       "$PY_STDLIB"/lib2to3 "$PY_STDLIB"/pydoc_data "$PY_STDLIB"/turtledemo \
       "$PY_STDLIB"/unittest "$PY_STDLIB"/test "$PY_STDLIB"/site-packages
mkdir -p "$PY_STDLIB/site-packages"
rm -f "$PY_STDLIB"/lib-dynload/_tkinter* "$PY_STDLIB"/lib-dynload/_crypt* \
      "$PY_STDLIB"/lib-dynload/_curses* "$PY_STDLIB"/lib-dynload/readline* \
      "$PY_STDLIB"/lib-dynload/_posixshmem*
# Оставляем только основной интерпретатор; python3/python — относительные ссылки.
PY_CUR="$(find "$PY_HOME/bin" -maxdepth 1 -type f -name 'python3.*' | head -n 1)"
[ -n "$PY_CUR" ] || die "не найден исполняемый файл Python в $PY_HOME/bin"
PY_CUR_NAME="$(basename "$PY_CUR")"
cp "$PY_CUR" "$BUILD_ROOT/.python-bin.$$"
find "$PY_HOME/bin" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
mv "$BUILD_ROOT/.python-bin.$$" "$PY_HOME/bin/$PY_CUR_NAME"
ln -sf "$PY_CUR_NAME" "$PY_HOME/bin/python3"
ln -sf "$PY_CUR_NAME" "$PY_HOME/bin/python"
chmod +x "$PY_HOME/bin/$PY_CUR_NAME"
if command -v strip >/dev/null 2>&1; then
  strip "$PY_HOME/bin/$PY_CUR_NAME" 2>/dev/null || true
fi
# Проверяем, что встроенный Python самодостаточен (без системного PATH).
if ! env -i HOME="$BUILD_ROOT" PYTHONHOME="$PY_HOME" PYTHONNOUSERSITE=1 \
      "$PY_HOME/bin/python3" -c 'import sqlite3, ssl, ctypes, http.server, json, zlib' >/dev/null 2>&1; then
  die "встроенный Python не прошёл проверку (sqlite3/ssl/ctypes/http.server)"
fi

cp "$ROOT/kb.py" "$APPDIR/usr/share/${APP_ID}/kb.py"
# Копируем только пакет приложения (код + static/vendor), без data/ и кешей.
tar -C "$ROOT" \
    --exclude='__pycache__' --exclude='*.pyc' --exclude='*.pyo' \
    -cf - app | tar -C "$APPDIR/usr/share/${APP_ID}" -xf -
[ -f "$ROOT/README.md" ] && cp "$ROOT/README.md" "$APPDIR/usr/share/doc/${APP_ID}/README.md"

# Защита от случайного попадания пользовательской базы в AppImage.
if find "$APPDIR" \( -name '*.sqlite3' -o -name '*.sqlite' -o -name 'kb.sqlite3' \) -print -quit | grep -q .; then
  die "в AppDir обнаружена база данных — пользовательские данные не должны попадать в AppImage"
fi
[ ! -e "$APPDIR/usr/share/${APP_ID}/data" ] || die "папка data не должна попадать в AppImage"

# Иконка приложения (копируется в AppDir, в интерфейсе используется своя).
ICON_SRC="$ROOT/app/static/app-icon.png"
[ -f "$ICON_SRC" ] || ICON_SRC="$ROOT/app/static/tray-icon.png"
cp "$ICON_SRC" "$APPDIR/${APP_ID}.png"
cp "$ICON_SRC" "$APPDIR/usr/share/icons/hicolor/256x256/apps/${APP_ID}.png"
cp "$ICON_SRC" "$APPDIR/usr/share/icons/hicolor/128x128/apps/${APP_ID}.png"

cat > "$APPDIR/${APP_ID}.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Knowledge Base
Name[ru]=База знаний
GenericName=Knowledge Base
Comment=Local knowledge base for HTML, PDF, images and notes
Comment[ru]=Локальная база знаний: HTML, PDF, изображения и заметки
Exec=html-kb
Icon=html-kb
Terminal=false
Categories=Office;Utility;
StartupNotify=false
DESKTOP
cp "$APPDIR/${APP_ID}.desktop" "$APPDIR/usr/share/applications/${APP_ID}.desktop"

# Запускалка AppImage.
cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
set -eu
# Определяем каталог AppDir без внешних утилит (работает даже с пустым PATH).
SELF="$0"
case "$SELF" in
  */*) SELF_DIR="${SELF%/*}" ;;
  *) SELF_DIR="." ;;
esac
HERE="$(CDPATH= cd -- "$SELF_DIR" && pwd)"
export APPDIR="${APPDIR:-$HERE}"
# Признак запуска из AppImage: база хранится вне смонтированного (read-only)
# образа, в ~/.local/share/html-kb (или $XDG_DATA_HOME/html-kb / $KB_DATA).
export KB_APPIMAGE=1
export PYTHONDONTWRITEBYTECODE=1
export PYTHONUNBUFFERED=1
export PYTHONNOUSERSITE=1
unset PYTHONPATH 2>/dev/null || true

PY_HOME="$HERE/usr/python"
PY="$PY_HOME/bin/python3"
KB_MAIN="$HERE/usr/share/html-kb/kb.py"
[ -x "$PY" ] || { echo "html-kb: не найден встроенный Python ($PY)" >&2; exit 1; }
[ -f "$KB_MAIN" ] || { echo "html-kb: не найден $KB_MAIN" >&2; exit 1; }
export PYTHONHOME="$PY_HOME"

# Запуск без аргументов (например, двойным щелчком) открывает приложение.
# `AppImage --bg` без подкоманды тоже понимается как `serve --bg`.
if [ "$#" -eq 0 ]; then
  set -- serve
elif [ "$1" = "--bg" ]; then
  set -- serve "$@"
fi
exec "$PY" "$KB_MAIN" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/usr/bin/${APP_ID}" <<'LAUNCHER'
#!/bin/sh
set -eu
SELF="$0"
case "$SELF" in
  */*) SELF_DIR="${SELF%/*}" ;;
  *) SELF_DIR="." ;;
esac
HERE="$(CDPATH= cd -- "$SELF_DIR" && pwd)"
exec "$HERE/../../AppRun" "$@"
LAUNCHER
chmod +x "$APPDIR/usr/bin/${APP_ID}"

# --- Сборка AppImage --------------------------------------------------------
mkdir -p "$OUTPUT_DIR"
rm -f "$OUTPUT"
log "Сборка AppImage: $OUTPUT"
(
  cd "$BUILD_ROOT"
  ARCH="$APPIMAGE_ARCH" VERSION="$VERSION" APPIMAGE_EXTRACT_AND_RUN=1 \
    "$TOOL" --no-appstream "$APPDIR" "$OUTPUT"
)
[ -f "$OUTPUT" ] || die "appimagetool не создал $OUTPUT"
chmod +x "$OUTPUT"
log "Готово: $OUTPUT ($(du -h "$OUTPUT" | cut -f1)) — Python ${PYTHON_VERSION} и зависимости встроены"
log "База при запуске AppImage будет создана вне приложения: ${XDG_DATA_HOME:-$HOME/.local/share}/html-kb"
