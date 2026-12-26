"""Автономная иконка в трее через StatusNotifierItem (D-Bus).

Реализация не требует GTK, PyGObject, libappindicator и zenity: используется
только чистый Python-пакет jeepney (лежит в app/vendor) и системный
сессионный D-Bus, который есть в любом графическом окружении Linux.

Меню (DBusMenu):
  * текущий адрес (и сетевые адреса при включённой локальной сети);
  * «Открыть в браузере»;
  * «Настройки…» / «Изменить порт…» — открывают страницу настроек в браузере;
  * «Доступ из локальной сети: включён/выключен» — переключает доступ;
  * «Выход» — останавливает приложение.

Если сессионной шины или StatusNotifierWatcher нет, трей недоступен —
сервер при этом продолжает работать без иконки.
"""
from __future__ import annotations

import os
import signal
from pathlib import Path

from . import i18n

ICON_SIZES = (22, 32, 64, 128)
STATIC_DIR = Path(__file__).resolve().parent / "static"


class SniUnavailable(Exception):
    pass


def _ensure_bus_env() -> None:
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    uid = os.getuid()
    for candidate in (
        Path(f"/run/user/{uid}/bus"),
        Path(os.environ.get("XDG_RUNTIME_DIR", "")) / "bus"
        if os.environ.get("XDG_RUNTIME_DIR")
        else None,
    ):
        if candidate is not None and candidate.exists():
            os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={candidate}"
            return


def preconditions() -> tuple[bool, str]:
    _ensure_bus_env()
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False, "нет сессионной шины D-Bus"
    try:
        import jeepney  # noqa: F401
        from jeepney.io.blocking import open_dbus_connection  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, f"модуль jeepney недоступен: {exc}"
    return True, ""


def _icon_pixmaps() -> list[tuple[int, int, bytes]]:
    result: list[tuple[int, int, bytes]] = []
    for size in ICON_SIZES:
        path = STATIC_DIR / f"tray-icon-{size}.argb"
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if len(data) == size * size * 4:
            result.append((size, size, data))
    return result


class _SniTray:
    IFACE_ITEM = "org.kde.StatusNotifierItem"
    IFACE_PROPS = "org.freedesktop.DBus.Properties"
    IFACE_INTROSPECT = "org.freedesktop.DBus.Introspectable"
    IFACE_PEER = "org.freedesktop.DBus.Peer"
    IFACE_MENU = "com.canonical.dbusmenu"
    ITEM_PATH = "/StatusNotifierItem"
    MENU_PATH = "/MenuBar"

    def __init__(self, controller, on_quit, conn, icon_name: str, icon_theme_path: str | None) -> None:
        from jeepney.wrappers import DBusAddress, new_method_call

        self.controller = controller
        self.on_quit = on_quit
        self.conn = conn
        self.icon_name = icon_name
        self.icon_theme_path = icon_theme_path or ""
        self.pixmaps = _icon_pixmaps()
        self.revision = 1
        self.dirty = False
        self.stop_requested = False

        self.title = ""
        self._item_props: dict[str, tuple[str, object]] = {}
        self._menu_items: list[tuple[int, dict]] = []
        self._actions: dict[int, str] = {}
        self._root_props: dict[str, tuple[str, object]] = {
            "children-display": ("s", "submenu"),
            "visible": ("b", True),
        }

        self._refresh_snapshot(initial=True)

        watcher = DBusAddress(
            "/StatusNotifierWatcher",
            bus_name="org.kde.StatusNotifierWatcher",
            interface="org.kde.StatusNotifierWatcher",
        )
        service = self.conn.unique_name + self.ITEM_PATH
        try:
            reply = self.conn.send_and_get_reply(
                new_method_call(
                    watcher,
                    "RegisterStatusNotifierItem",
                    "s",
                    (service,),
                ),
                timeout=5,
            )
        except Exception as exc:  # noqa: BLE001
            raise SniUnavailable(
                f"StatusNotifierWatcher недоступен: {exc}"
            ) from exc
        if getattr(reply.header, "message_type", None) == 3:  # error
            raise SniUnavailable(
                "StatusNotifierWatcher отклонил регистрацию иконки"
            )

        controller.add_listener(self._on_controller_changed)

    # ------------------------------------------------------------------
    # Меню / свойства
    # ------------------------------------------------------------------

    def _on_controller_changed(self) -> None:
        self.dirty = True

    def _refresh_snapshot(self, *, initial: bool = False) -> None:
        c = self.controller
        title = i18n.tr(c.tooltip_title())
        self.title = title
        tooltip = ("", [], title, title)
        self._item_props = {
            "Category": ("s", "ApplicationStatus"),
            "Id": ("s", "html-kb"),
            "Title": ("s", title),
            "Status": ("s", "Active"),
            "WindowId": ("i", 0),
            "IconName": ("s", self.icon_name),
            "IconThemePath": ("s", self.icon_theme_path),
            "IconPixmap": ("a(iiay)", self.pixmaps),
            "OverlayIconName": ("s", ""),
            "OverlayIconPixmap": ("a(iiay)", []),
            "AttentionIconName": ("s", ""),
            "AttentionIconPixmap": ("a(iiay)", []),
            "AttentionMovieName": ("s", ""),
            "ToolTip": ("(sa(iiay)ss)", tooltip),
            "ItemIsMenu": ("b", True),
            "Menu": ("o", self.MENU_PATH),
        }

        items: list[tuple[int, dict]] = []
        actions: dict[int, str] = {}
        idx = 100
        for label, url in c.address_items():
            text = f"Сейчас: {url}" if label == "Адрес" else f"В сети: {url}"
            items.append((idx, self._props_text(i18n.tr(text), enabled=False)))
            idx += 1

        items.append((900, {"type": ("s", "separator"), "visible": ("b", True)}))

        items.append((10, self._props_text(i18n.tr("Открыть в браузере"))))
        actions[10] = "open"
        items.append((11, self._props_text(i18n.tr("Настройки…"))))
        actions[11] = "settings"
        items.append(
            (12, self._props_text(i18n.tr(f"Изменить порт (сейчас {c.port})…")))
        )
        actions[12] = "settings"
        lan_label = (
            "Доступ из локальной сети: включён"
            if c.lan
            else "Доступ из локальной сети: выключен"
        )
        lan_props = self._props_text(i18n.tr(lan_label))
        lan_props["toggle-type"] = ("s", "checkmark")
        lan_props["toggle-state"] = ("i", 1 if c.lan else 0)
        items.append((13, lan_props))
        actions[13] = "toggle_lan"

        items.append((901, {"type": ("s", "separator"), "visible": ("b", True)}))
        items.append((14, self._props_text(i18n.tr("Выход"))))
        actions[14] = "quit"

        self._menu_items = items
        self._actions = actions

        if not initial:
            self.revision += 1
            self._emit_updates()

    @staticmethod
    def _props_text(label: str, *, enabled: bool = True) -> dict:
        return {
            "type": ("s", "standard"),
            "label": ("s", label),
            "enabled": ("b", bool(enabled)),
            "visible": ("b", True),
        }

    def _emit_updates(self) -> None:
        from jeepney.wrappers import DBusAddress, new_signal

        title = self.title
        tooltip = ("", [], title, title)
        try:
            self.conn.send(
                new_signal(
                    DBusAddress(self.ITEM_PATH, interface=self.IFACE_ITEM),
                    "NewTitle",
                )
            )
            self.conn.send(
                new_signal(
                    DBusAddress(self.ITEM_PATH, interface=self.IFACE_PROPS),
                    "PropertiesChanged",
                    "sa{sv}as",
                    (
                        self.IFACE_ITEM,
                        {
                            "Title": ("s", title),
                            "ToolTip": ("(sa(iiay)ss)", tooltip),
                        },
                        [],
                    ),
                )
            )
            self.conn.send(
                new_signal(
                    DBusAddress(self.MENU_PATH, interface=self.IFACE_MENU),
                    "LayoutUpdated",
                    "ui",
                    (self.revision, 0),
                )
            )
        except Exception:
            pass

    def _menu_props(self) -> dict[str, tuple[str, object]]:
        return {
            "Version": ("u", 3),
            "TextDirection": ("s", "ltr"),
            "Status": ("s", "normal"),
            "IconThemePath": ("as", []),
        }

    def _layout(self, parent_id: int) -> tuple[int, dict, list]:
        if parent_id != 0:
            return (parent_id, {}, [])
        children = [
            ("(ia{sv}av)", (item_id, props, []))
            for item_id, props in self._menu_items
        ]
        return (0, self._root_props, children)

    def _item_map(self) -> dict[int, dict]:
        mapping: dict[int, dict] = {0: self._root_props}
        for item_id, props in self._menu_items:
            mapping[item_id] = props
        return mapping

    def _filter_props(self, props: dict, names: list[str]) -> dict:
        if not names:
            return dict(props)
        wanted = {str(n) for n in names}
        return {k: v for k, v in props.items() if k in wanted}

    def _handle_menu_event(self, item_id: int, event_id: str) -> None:
        if event_id not in ("clicked", ""):
            return
        action = self._actions.get(int(item_id))
        if not action:
            return
        try:
            if action == "open":
                self.controller.open_browser()
            elif action == "settings":
                self.controller.open_settings()
            elif action == "toggle_lan":
                self.controller.set_lan(not self.controller.lan)
                self.dirty = True
            elif action == "quit":
                self.stop_requested = True
                try:
                    self.on_quit()
                except Exception:
                    pass
        except Exception as exc:  # noqa: BLE001
            print(f"html-kb tray: {exc}", flush=True)

    # ------------------------------------------------------------------
    # D-Bus вызовы
    # ------------------------------------------------------------------

    def _introspect_item(self) -> str:
        return """<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
"http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
    <signal name="NewTitle"/><signal name="NewIcon"/><signal name="NewStatus"><arg type="s"/></signal>
  </interface>
  <interface name="org.freedesktop.DBus.Properties">
    <method name="Get"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
    <method name="GetAll"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
    <method name="Set"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/></method>
  </interface>
  <interface name="org.freedesktop.DBus.Introspectable">
    <method name="Introspect"><arg type="s" direction="out"/></method>
  </interface>
</node>"""

    def _introspect_menu(self) -> str:
        return """<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
"http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
      <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" direction="in"/><arg type="as" direction="in"/>
      <arg type="a(ia{sv})" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" direction="in"/><arg type="b" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/>
    </method>
    <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
  </interface>
  <interface name="org.freedesktop.DBus.Properties">
    <method name="Get"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
    <method name="GetAll"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
  </interface>
  <interface name="org.freedesktop.DBus.Introspectable">
    <method name="Introspect"><arg type="s" direction="out"/></method>
  </interface>
</node>"""

    def dispatch(self, msg):
        from jeepney.low_level import HeaderFields, MessageType
        from jeepney.wrappers import new_error, new_method_return

        if msg.header.message_type != MessageType.method_call:
            return None
        member = msg.header.fields.get(HeaderFields.member)
        iface = msg.header.fields.get(HeaderFields.interface)
        path = msg.header.fields.get(HeaderFields.path)
        body = msg.body

        def ok(signature=None, out=()):
            return new_method_return(msg, signature, out)

        def err(name: str, text: str):
            return new_error(msg, name, "s", (text,))

        try:
            # Общие интерфейсы
            if iface == self.IFACE_PEER and member == "Ping":
                return ok()
            if iface == self.IFACE_INTROSPECT and member == "Introspect":
                xml = (
                    self._introspect_menu()
                    if path == self.MENU_PATH
                    else self._introspect_item()
                )
                return ok("s", (xml,))

            if iface == self.IFACE_PROPS:
                table = None
                if path == self.ITEM_PATH:
                    table = self._item_props
                elif path == self.MENU_PATH:
                    table = self._menu_props()
                if member == "Get":
                    interface_name, prop_name = body
                    if table is None:
                        return err(
                            "org.freedesktop.DBus.Error.UnknownObject",
                            f"Unknown object {path}",
                        )
                    if interface_name == self.IFACE_ITEM and path == self.ITEM_PATH:
                        pass
                    elif interface_name == self.IFACE_MENU and path == self.MENU_PATH:
                        pass
                    elif interface_name not in (self.IFACE_ITEM, self.IFACE_MENU):
                        return err(
                            "org.freedesktop.DBus.Error.UnknownInterface",
                            str(interface_name),
                        )
                    if str(prop_name) in table:
                        return ok("v", (table[str(prop_name)],))
                    return err(
                        "org.freedesktop.DBus.Error.UnknownProperty",
                        str(prop_name),
                    )
                if member == "GetAll":
                    (interface_name,) = body
                    if table is None:
                        return err(
                            "org.freedesktop.DBus.Error.UnknownObject",
                            f"Unknown object {path}",
                        )
                    if interface_name == self.IFACE_ITEM and path == self.ITEM_PATH:
                        return ok("a{sv}", (table,))
                    if interface_name == self.IFACE_MENU and path == self.MENU_PATH:
                        return ok("a{sv}", (table,))
                    if path == self.ITEM_PATH and interface_name == self.IFACE_PROPS:
                        return ok("a{sv}", ({},))
                    return err(
                        "org.freedesktop.DBus.Error.UnknownInterface",
                        str(interface_name),
                    )
                if member == "Set":
                    return err(
                        "org.freedesktop.DBus.Error.PropertyReadOnly",
                        "Properties are read-only",
                    )

            # StatusNotifierItem
            if path == self.ITEM_PATH and iface == self.IFACE_ITEM:
                if member in ("Activate", "SecondaryActivate", "ContextMenu", "Scroll"):
                    return ok()
                return err(
                    "org.freedesktop.DBus.Error.UnknownMethod",
                    f"Unknown method {member}",
                )

            # DBusMenu
            if path == self.MENU_PATH and iface == self.IFACE_MENU:
                if member == "GetLayout":
                    parent_id, _depth, names = body
                    parent_id = int(parent_id)
                    layout = self._layout(parent_id)
                    if names and parent_id == 0:
                        # Отфильтровать свойства по запросу хоста.
                        layout = (
                            layout[0],
                            self._filter_props(layout[1], list(names)),
                            [
                                (
                                    sig,
                                    (
                                        node[0],
                                        self._filter_props(node[1], list(names)),
                                        node[2],
                                    ),
                                )
                                for sig, node in layout[2]
                            ],
                        )
                    return ok("u(ia{sv}av)", (self.revision, layout))
                if member == "GetGroupProperties":
                    ids, names = body
                    mapping = self._item_map()
                    want_ids = [int(i) for i in ids] if ids else list(mapping.keys())
                    result = []
                    for item_id in want_ids:
                        if item_id in mapping:
                            result.append(
                                (item_id, self._filter_props(mapping[item_id], list(names)))
                            )
                    return ok("a(ia{sv})", (result,))
                if member == "GetProperty":
                    item_id, prop_name = body
                    item_id = int(item_id)
                    props = self._item_map().get(item_id)
                    if props is None:
                        return err(
                            "com.canonical.dbusmenu.Error.IdDoesNotExist",
                            str(item_id),
                        )
                    if str(prop_name) in props:
                        return ok("v", (props[str(prop_name)],))
                    return err(
                        "org.freedesktop.DBus.Error.UnknownProperty",
                        str(prop_name),
                    )
                if member == "Event":
                    item_id, event_id, _data, _timestamp = body
                    self._handle_menu_event(int(item_id), str(event_id))
                    return ok()
                if member == "EventGroup":
                    (events,) = body
                    id_errors = []
                    for event in events or []:
                        try:
                            item_id, event_id, _data, _timestamp = event
                            self._handle_menu_event(int(item_id), str(event_id))
                        except Exception:
                            if isinstance(event, (tuple, list)) and event:
                                id_errors.append(int(event[0]))
                    return ok("ai", (id_errors,))
                if member == "AboutToShow":
                    return ok("b", (False,))
                if member == "AboutToShowGroup":
                    return ok("aiai", ([], []))
                return err(
                    "org.freedesktop.DBus.Error.UnknownMethod",
                    f"Unknown method {member}",
                )

            return err(
                "org.freedesktop.DBus.Error.UnknownMethod",
                f"Unknown method {member} on {path}",
            )
        except Exception as exc:  # noqa: BLE001
            return err("org.freedesktop.DBus.Error.Failed", str(exc))

    def run(self) -> None:
        from jeepney.low_level import MessageType

        try:
            while not self.stop_requested:
                if self.dirty:
                    self.dirty = False
                    self._refresh_snapshot(initial=False)
                try:
                    msg = self.conn.receive(timeout=0.15)
                except TimeoutError:
                    continue
                except (ConnectionResetError, OSError):
                    break
                reply = self.dispatch(msg)
                if reply is not None:
                    no_reply = bool(
                        getattr(msg.header, "flags", 0) & 1
                    )
                    if not no_reply:
                        try:
                            self.conn.send(reply)
                        except (OSError, BrokenPipeError):
                            break
        finally:
            try:
                self.controller.remove_listener(self._on_controller_changed)
            except Exception:
                pass
            try:
                self.conn.close()
            except Exception:
                pass


def run_tray(controller) -> None:
    """Запускает SNI-иконку в текущем потоке до выхода/сигнала."""
    ok, reason = preconditions()
    if not ok:
        raise SniUnavailable(reason)
    try:
        from jeepney.io.blocking import open_dbus_connection
    except Exception as exc:  # noqa: BLE001
        raise SniUnavailable(str(exc)) from exc
    try:
        # Подготовка иконки та же, что и для GTK-трея.
        try:
            from .desktop import _prepare_icon

            icon_name, icon_theme_path = _prepare_icon()
        except Exception:
            icon_name, icon_theme_path = "kb-tray", None
        conn = open_dbus_connection("SESSION")
    except Exception as exc:  # noqa: BLE001
        raise SniUnavailable(f"не удалось подключиться к D-Bus: {exc}") from exc

    tray = _SniTray(controller, lambda: None, conn, icon_name, icon_theme_path)

    def _stop(_signum, _frame):
        tray.stop_requested = True

    old_int = signal.getsignal(signal.SIGINT)
    old_term = signal.getsignal(signal.SIGTERM)
    try:
        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
    except Exception:
        pass
    try:
        tray.run()
    finally:
        try:
            signal.signal(signal.SIGINT, old_int)
            signal.signal(signal.SIGTERM, old_term)
        except Exception:
            pass
