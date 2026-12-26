"""Настройки запуска и иконка в системном трее (StatusNotifierItem).

Модуль отвечает за:
- хранение порта и разрешения доступа из локальной сети в
  ``~/.config/html-kb/settings.json`` (или ``$XDG_CONFIG_HOME`` / ``$KB_CONFIG``);
- запуск/перезапуск HTTP-сервера при изменении порта или режима сети;
- иконку в трее с меню: текущий адрес, открыть в браузере, изменить порт,
  включить/выключить доступ из локальной сети, выход.

Для трея используется GTK 3 и библиотека libayatana-appindicator3 (через ctypes,
чтобы не требовать GI-typelib). Если графического окружения или библиотеки нет,
``kb serve`` продолжает работать как обычный сервер в терминале.
"""
from __future__ import annotations

import ctypes
import errno
import os
import re
import shutil
import signal
import socket
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

from . import i18n
from .settings import (
    DEFAULT_PORT,
    config_path,
    load_settings,
    save_settings,
)
from .web import KBHandler, KBHTTPServer

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
WILDCARD_HOSTS = {"0.0.0.0", "::", ""}


class TrayUnavailable(Exception):
    """Иконку в трее создать не удалось (нет графики/GTK/трея)."""


# ---------------------------------------------------------------------------
# Сеть
# ---------------------------------------------------------------------------


def is_loopback_host(host: str) -> bool:
    return (host or "").strip().lower() in LOOPBACK_HOSTS


def is_lan_host(host: str) -> bool:
    return not is_loopback_host(host)


def lan_addresses() -> list[str]:
    """IPv4-адреса машины в локальной сети (без 127.*)."""
    found: list[str] = []
    try:
        result = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        for line in result.stdout.splitlines():
            match = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+)/", line)
            if match:
                ip = match.group(1)
                if ip not in found and not ip.startswith("127."):
                    found.append(ip)
    except Exception:
        pass
    if not found:
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.settimeout(0.4)
            try:
                probe.connect(("192.0.2.1", 80))
                ip = probe.getsockname()[0]
                if ip and not ip.startswith("127.") and ip not in found:
                    found.append(ip)
            finally:
                probe.close()
        except Exception:
            pass
    return found


# ---------------------------------------------------------------------------
# Управление HTTP-сервером
# ---------------------------------------------------------------------------


class ServerController:
    """HTTP-сервер, который можно перезапускать на другом порту/адресе."""

    def __init__(
        self,
        data_dir: Path,
        db_path: Path,
        host: str,
        port: int,
        *,
        persist: bool = True,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.db_path = Path(db_path)
        self.host = host
        self.port = int(port)
        self.persist = persist
        self._lock = threading.RLock()
        self._server: KBHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._restarting = False
        self._listeners: list = []

    def add_listener(self, callback) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback) -> None:
        with self._lock:
            try:
                self._listeners.remove(callback)
            except ValueError:
                pass

    def notify_changed(self) -> None:
        self._notify_changed()

    def _notify_changed(self) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback()
            except Exception:
                pass

    @property
    def lan(self) -> bool:
        return is_lan_host(self.host)

    def start(self) -> None:
        with self._lock:
            if self._server is not None:
                return
            sock = KBHTTPServer(
                (self.host, self.port),
                KBHandler,
                data_dir=self.data_dir,
                db_path=self.db_path,
            )
            sock.controller = self  # type: ignore[attr-defined]
            thread = threading.Thread(
                target=sock.serve_forever,
                kwargs={"poll_interval": 0.1},
                name="kb-http",
                daemon=True,
            )
            self._server = sock
            self._thread = thread
            thread.start()

    def stop(self) -> None:
        with self._lock:
            sock = self._server
            thread = self._thread
            self._server = None
            self._thread = None
        if sock is not None:
            try:
                sock.shutdown()
            except Exception:
                pass
            try:
                sock.server_close()
            except Exception:
                pass
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def wait(self) -> None:
        """Блокирует, пока сервер работает (включая перезапуски со сменой порта)."""
        while True:
            with self._lock:
                restarting = self._restarting
                server = self._server
                thread = self._thread
            if not restarting and server is None and (thread is None or not thread.is_alive()):
                return
            if thread is not None and thread.is_alive():
                thread.join(timeout=0.2)
            else:
                time.sleep(0.05)

    def _restart(self, host: str, port: int) -> None:
        old_host, old_port = self.host, self.port
        with self._lock:
            self._restarting = True
        try:
            self.stop()
            self.host, self.port = host, int(port)
            try:
                self.start()
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE:
                    reason = "порт уже занят"
                elif exc.errno == errno.EACCES:
                    reason = "нет прав на использование порта"
                else:
                    reason = exc.strerror or str(exc)
                self.host, self.port = old_host, old_port
                try:
                    self.start()
                except Exception:
                    pass
                raise RuntimeError(i18n.tr(f"Не удалось открыть порт {port}: {reason}")) from exc
        finally:
            with self._lock:
                self._restarting = False

    def apply(self, port: int, lan: bool) -> None:
        """Атомарно применяет новый порт и режим сети (с откатом при ошибке)."""
        try:
            port = int(port)
        except (TypeError, ValueError) as exc:
            raise ValueError(i18n.tr("Порт должен быть числом от 1 до 65535")) from exc
        if not 1 <= port <= 65535:
            raise ValueError(i18n.tr("Порт должен быть числом от 1 до 65535"))
        enabled = bool(lan)
        with self._lock:
            new_host = "0.0.0.0" if enabled else "127.0.0.1"
            changed = port != self.port or new_host != self.host
            if changed:
                self._restart(new_host, port)
            if self.persist:
                save_settings(self.port, self.lan)
            if changed:
                self._notify_changed()

    def change_port(self, port: int) -> None:
        with self._lock:
            self.apply(port, self.lan)

    def set_lan(self, enabled: bool) -> None:
        with self._lock:
            self.apply(self.port, bool(enabled))

    def primary_url(self) -> str:
        host = self.host
        if host in WILDCARD_HOSTS:
            shown = "127.0.0.1"
        else:
            shown = host
        if ":" in shown and not shown.startswith("["):
            shown = f"[{shown}]"
        return f"http://{shown}:{self.port}/"

    def address_items(self) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = [("Адрес", self.primary_url())]
        if self.lan and self.host in WILDCARD_HOSTS:
            ips = lan_addresses()
            if ips:
                for ip in ips:
                    items.append(("В сети", f"http://{ip}:{self.port}/"))
            else:
                items.append(("В сети", "IP-адрес не определён"))
        return items

    def tooltip_title(self) -> str:
        addresses = self.address_items()
        title = f"База знаний — {addresses[0][1]}"
        extra = [url for label, url in addresses[1:]]
        if extra:
            title += " · " + ", ".join(extra)
        return title

    def open_url(self, path_or_url: str) -> None:
        if path_or_url.startswith(("http://", "https://")):
            url = path_or_url
        else:
            url = self.primary_url().rstrip("/") + "/" + path_or_url.lstrip("/")

        def worker() -> None:
            opener = shutil.which("xdg-open")
            try:
                if opener:
                    subprocess.Popen(
                        [opener, url],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                else:
                    webbrowser.open(url)
            except Exception:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def open_browser(self) -> None:
        self.open_url("/")

    def open_settings(self, anchor: str = "server") -> None:
        self.open_url(f"/settings#{anchor}")


# ---------------------------------------------------------------------------
# Диалоги и уведомления (zenity/yad/kdialog, notify-send)
# ---------------------------------------------------------------------------


def _dialog_tool() -> tuple[str | None, str | None]:
    for name in ("zenity", "yad", "kdialog"):
        path = shutil.which(name)
        if path:
            return name, path
    return None, None


def prompt_text(title: str, text: str, initial: str = "") -> str | None:
    tool, path = _dialog_tool()
    if not tool or not path:
        return None
    if tool == "zenity":
        cmd = [
            path,
            "--entry",
            f"--title={title}",
            f"--text={text}",
            f"--entry-text={initial}",
            "--width=380",
        ]
    elif tool == "yad":
        cmd = [
            path,
            "--entry",
            f"--title={title}",
            f"--text={text}",
            f"--entry-text={initial}",
            "--width=380",
        ]
    else:
        cmd = [path, "--title", title, "--inputbox", text, initial]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except Exception:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _notify(title: str, message: str, *, error: bool = False) -> None:
    title = i18n.tr(title)
    message = i18n.tr(message)
    send = shutil.which("notify-send")
    if send:
        try:
            cmd = [send, title, message]
            if error:
                cmd[1:1] = ["-u", "critical"]
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except Exception:
            pass
    if error:
        tool, path = _dialog_tool()
        if tool == "zenity" and path:
            try:
                subprocess.Popen(
                    [path, "--error", f"--title={title}", f"--text={message}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Системный трей (GTK 3 + libayatana-appindicator3)
# ---------------------------------------------------------------------------


def _load_gtk():
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk

        return Gtk, GLib
    except Exception as exc:
        raise TrayUnavailable(f"GTK 3 недоступен: {exc}") from exc


def _load_appindicator():
    try:
        import ctypes.util

        candidates = [
            "libayatana-appindicator3.so.1",
            "libayatana-appindicator3.so",
            "libappindicator3.so.1",
            "libappindicator3.so",
        ]
        found = ctypes.util.find_library("ayatana-appindicator3")
        if found:
            candidates.append(found)
        found = ctypes.util.find_library("appindicator3")
        if found:
            candidates.append(found)
        lib = None
        for name in candidates:
            try:
                lib = ctypes.CDLL(name)
                break
            except OSError:
                continue
        if lib is None:
            raise TrayUnavailable("не найдена библиотека libayatana-appindicator3")
        lib.app_indicator_new.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        lib.app_indicator_new.restype = ctypes.c_void_p
        lib.app_indicator_set_status.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.app_indicator_set_status.restype = None
        lib.app_indicator_set_menu.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.app_indicator_set_menu.restype = None
        lib.app_indicator_set_icon_full.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
        ]
        lib.app_indicator_set_icon_full.restype = None
        lib.app_indicator_set_icon_theme_path.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.app_indicator_set_icon_theme_path.restype = None
        lib.app_indicator_set_title.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.app_indicator_set_title.restype = None
        ctypes.pythonapi.PyCapsule_GetPointer.restype = ctypes.c_void_p
        ctypes.pythonapi.PyCapsule_GetPointer.argtypes = [ctypes.py_object, ctypes.c_char_p]
        return lib
    except TrayUnavailable:
        raise
    except Exception as exc:
        raise TrayUnavailable(f"libayatana-appindicator3 недоступна: {exc}") from exc


def _gpointer(widget) -> int:
    return ctypes.pythonapi.PyCapsule_GetPointer(widget.__gpointer__, None)


def _prepare_icon() -> tuple[str, str | None]:
    """Готовит PNG-иконку в кеше; возвращает (имя_иконки, путь_темы_иконок)."""
    src = Path(__file__).resolve().parent / "static" / "tray-icon.png"
    cache_base = os.environ.get("XDG_CACHE_HOME")
    root = Path(cache_base).expanduser() if cache_base else Path.home() / ".cache"
    icon_dir = root / "html-kb" / "icons"
    try:
        if not src.is_file():
            raise OSError("нет tray-icon.png")
        icon_dir.mkdir(parents=True, exist_ok=True)
        dst = icon_dir / "kb-tray.png"
        data = src.read_bytes()
        if not dst.is_file() or dst.read_bytes() != data:
            tmp = dst.with_name(f".kb-tray.{os.getpid()}.png")
            tmp.write_bytes(data)
            os.replace(tmp, dst)
        return "kb-tray", str(icon_dir)
    except Exception:
        return "accessories-dictionary", None


class _TrayUI:
    def __init__(self, controller: ServerController, quit_callback, Gtk, GLib, lib) -> None:
        self.controller = controller
        self.quit_callback = quit_callback
        self.Gtk = Gtk
        self.GLib = GLib
        self.lib = lib
        self._building = False
        self._port_dialog_open = False
        self._closed = False

        # libayatana-appindicator печатает предупреждение о deprecated — гасим.
        try:
            GLib.log_set_handler(
                "libayatana-appindicator",
                GLib.LogLevelFlags.LEVEL_WARNING,
                lambda *args: None,
            )
        except Exception:
            pass

        self.menu = Gtk.Menu()
        self.icon_name, self.icon_theme_path = _prepare_icon()
        self.indicator = lib.app_indicator_new(
            f"html_kb_{os.getpid()}".encode("utf-8"),
            self.icon_name.encode("utf-8"),
            0,  # APP_INDICATOR_CATEGORY_APPLICATION_STATUS
        )
        if not self.indicator:
            raise TrayUnavailable("не удалось создать индикатор")
        if self.icon_theme_path:
            lib.app_indicator_set_icon_theme_path(
                self.indicator, self.icon_theme_path.encode("utf-8")
            )
        lib.app_indicator_set_icon_full(
            self.indicator, self.icon_name.encode("utf-8"), "База знаний".encode("utf-8")
        )
        lib.app_indicator_set_status(self.indicator, 1)  # ACTIVE
        lib.app_indicator_set_menu(self.indicator, _gpointer(self.menu))
        self.controller.add_listener(self._on_controller_changed)
        self._rebuild_menu()

    def _on_controller_changed(self) -> None:
        if self._closed:
            return
        try:
            self.GLib.idle_add(self._refresh_now)
        except Exception:
            pass

    def _update_title(self) -> None:
        title = i18n.tr(self.controller.tooltip_title())
        try:
            self.lib.app_indicator_set_title(self.indicator, title.encode("utf-8"))
        except Exception:
            pass

    def _rebuild_menu(self) -> None:
        if self._closed:
            return
        Gtk = self.Gtk
        self._building = True
        try:
            for child in self.menu.get_children():
                self.menu.remove(child)

            for label, url in self.controller.address_items():
                text = f"Сейчас: {url}" if label == "Адрес" else f"В сети: {url}"
                item = Gtk.MenuItem(label=i18n.tr(text))
                item.set_sensitive(False)
                self.menu.append(item)

            self.menu.append(Gtk.SeparatorMenuItem())

            open_item = Gtk.MenuItem(label=i18n.tr("Открыть в браузере"))
            open_item.connect("activate", self._on_open)
            self.menu.append(open_item)

            port_item = Gtk.MenuItem(
                label=i18n.tr(f"Изменить порт (сейчас {self.controller.port})…")
            )
            port_item.connect("activate", self._on_port_item)
            self.menu.append(port_item)

            lan_label = (
                "Доступ из локальной сети: включён"
                if self.controller.lan
                else "Доступ из локальной сети: выключен"
            )
            lan_item = Gtk.CheckMenuItem(label=i18n.tr(lan_label))
            lan_item.set_active(self.controller.lan)
            lan_item.connect("toggled", self._on_lan_toggled)
            self.menu.append(lan_item)

            self.menu.append(Gtk.SeparatorMenuItem())

            quit_item = Gtk.MenuItem(label=i18n.tr("Выход"))
            quit_item.connect("activate", self._on_quit)
            self.menu.append(quit_item)

            self.menu.show_all()
        finally:
            self._building = False
        self._update_title()

    def _refresh_later(self) -> None:
        self.GLib.idle_add(self._refresh_now)

    def _refresh_now(self) -> bool:
        self._rebuild_menu()
        return False

    def _on_open(self, *_args) -> None:
        self.controller.open_browser()

    def _on_quit(self, *_args) -> None:
        self.quit_callback()

    def _on_lan_toggled(self, item) -> None:
        if self._building or self._closed:
            return
        enabled = bool(item.get_active())
        try:
            self.controller.set_lan(enabled)
            _notify(
                "База знаний",
                "Доступ из локальной сети включён"
                if enabled
                else "Доступ из локальной сети выключен",
            )
        except Exception as exc:
            _notify("База знаний", str(exc), error=True)
        self._refresh_later()

    def _on_port_item(self, *_args) -> None:
        if self._port_dialog_open or self._closed:
            return
        self._port_dialog_open = True
        current = self.controller.port

        def worker() -> None:
            value = prompt_text(
                i18n.tr("База знаний — порт"),
                i18n.tr("Порт для открытия в браузере (1–65535):"),
                str(current),
            )
            self.GLib.idle_add(self._apply_port_value, value)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_port_value(self, value) -> bool:
        self._port_dialog_open = False
        if self._closed or value is None:
            return False
        text = str(value).strip()
        try:
            port = int(text)
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            _notify(
                "База знаний",
                i18n.tr("Некорректный порт. Введите целое число от 1 до 65535."),
                error=True,
            )
            return False
        if port == self.controller.port:
            return False
        try:
            self.controller.change_port(port)
            _notify("База знаний", f"Порт изменён: {self.controller.primary_url()}")
            print(i18n.tr(f"Порт изменён: {self.controller.primary_url()}"), flush=True)
        except Exception as exc:
            _notify("База знаний", str(exc), error=True)
        self._rebuild_menu()
        return False

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.controller.remove_listener(self._on_controller_changed)
        except Exception:
            pass
        try:
            self.lib.app_indicator_set_status(self.indicator, 0)  # PASSIVE
        except Exception:
            pass


def _gtk_preconditions() -> tuple[bool, str]:
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False, "нет графической сессии (DISPLAY/WAYLAND_DISPLAY)"
    try:
        _load_gtk()
    except TrayUnavailable as exc:
        return False, str(exc)
    try:
        _load_appindicator()
    except TrayUnavailable as exc:
        return False, str(exc)
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        try:
            import dbus

            dbus.SessionBus()
        except Exception:
            return False, "нет доступа к сессионной шине D-Bus"
    return True, ""


def _sni_preconditions() -> tuple[bool, str]:
    try:
        from . import sni as _sni

        return _sni.preconditions()
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _tray_backend() -> str:
    value = os.environ.get("KB_TRAY_BACKEND", "auto").strip().lower()
    if value not in ("auto", "gtk", "sni"):
        return "auto"
    return value


def tray_preconditions() -> tuple[bool, str]:
    backend = _tray_backend()
    if backend == "gtk":
        return _gtk_preconditions()
    if backend == "sni":
        return _sni_preconditions()
    gtk_ok, gtk_reason = _gtk_preconditions()
    if gtk_ok:
        return True, ""
    sni_ok, sni_reason = _sni_preconditions()
    if sni_ok:
        return True, ""
    return False, gtk_reason or sni_reason


def run_tray(controller: ServerController) -> None:
    """Запускает иконку в трее (GTK/AppIndicator или автономный SNI/jeepney)."""
    backend = _tray_backend()
    sni_error = ""
    if backend in ("auto", "sni"):
        sni_ok, sni_reason = _sni_preconditions()
        if backend == "sni":
            if not sni_ok:
                raise TrayUnavailable(sni_reason)
            from . import sni as _sni

            _sni.run_tray(controller)
            return
        # В режиме auto сначала пробуем GTK, если он есть; иначе — чистый SNI.
        gtk_ok, gtk_reason = _gtk_preconditions()
        if gtk_ok:
            try:
                _run_gtk_tray(controller)
                return
            except TrayUnavailable as exc:
                sni_error = str(exc)
        if sni_ok:
            from . import sni as _sni

            try:
                _sni.run_tray(controller)
                return
            except Exception as exc:  # noqa: BLE001
                raise TrayUnavailable(str(exc)) from exc
        raise TrayUnavailable(sni_error or gtk_reason or sni_reason)

    # backend == "gtk"
    gtk_ok, gtk_reason = _gtk_preconditions()
    if not gtk_ok:
        raise TrayUnavailable(gtk_reason)
    _run_gtk_tray(controller)


def _run_gtk_tray(controller: ServerController) -> None:
    """Запускает GTK-цикл с иконкой в трее; блокирует до «Выход»/сигнала."""
    Gtk, GLib = _load_gtk()
    lib = _load_appindicator()
    try:
        Gtk.init([])
    except Exception as exc:
        raise TrayUnavailable(f"не удалось подключиться к дисплею: {exc}") from exc

    loop = GLib.MainLoop()
    holder: dict[str, _TrayUI] = {}

    def quit_app() -> None:
        tray = holder.get("tray")
        if tray is not None:
            tray.shutdown()
        loop.quit()

    try:
        tray = _TrayUI(controller, quit_app, Gtk, GLib, lib)
    except TrayUnavailable:
        raise
    except Exception as exc:
        raise TrayUnavailable(str(exc)) from exc
    holder["tray"] = tray

    def handle_signal(*_args) -> None:
        GLib.idle_add(lambda: (quit_app(), False)[1])

    old_int = signal.getsignal(signal.SIGINT)
    old_term = signal.getsignal(signal.SIGTERM)
    try:
        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)
    except Exception:
        pass
    # Периодический таймер позволяет Python обрабатывать сигналы в GLib-цикле.
    tick = GLib.timeout_add(250, lambda: True)
    try:
        loop.run()
    finally:
        try:
            GLib.source_remove(tick)
        except Exception:
            pass
        try:
            signal.signal(signal.SIGINT, old_int)
            signal.signal(signal.SIGTERM, old_term)
        except Exception:
            pass
        tray.shutdown()
