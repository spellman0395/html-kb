#!/usr/bin/env python3
"""База знаний для HTML-страниц, PDF и изображений.

Использование:
    ./kb serve [--host 127.0.0.1] [--port 8765]
    ./kb import ~/Downloads/saved-pages
    ./kb list
    ./kb stats
    ./kb reindex
    ./kb export [архив.zip]
    ./kb import-zip архив.zip [--yes]
"""
from __future__ import annotations

import argparse
import os
import select
import signal
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app import archive, desktop, i18n, store  # noqa: E402
from app.importer import import_path, iter_import_files  # noqa: E402
from app.search import reindex_all  # noqa: E402


def default_data_dir() -> Path:
    """Папка с базой по умолчанию.

    В AppImage (и при запуске через AppRun) база и файлы хранятся вне
    приложения — в пользовательском каталоге XDG data, потому что сама
    сборка AppImage доступна только для чтения. В исходниках по умолчанию
    используется ./data.
    """
    if os.environ.get("KB_APPIMAGE") or os.environ.get("APPIMAGE"):
        xdg = os.environ.get("XDG_DATA_HOME")
        root = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
        return root / "html-kb"
    return BASE_DIR / "data"


def resolve_data_dir(cli_data: Path | None = None) -> Path:
    """Выбирает папку базы: --data > $KB_DATA > настройка из settings.json > по умолчанию."""
    if cli_data is not None:
        return Path(cli_data).expanduser().resolve()
    env = os.environ.get("KB_DATA")
    if env:
        return Path(env).expanduser().resolve()
    try:
        configured = desktop.load_settings().get("data_dir") or ""
    except Exception:
        configured = ""
    if configured:
        return Path(str(configured)).expanduser().resolve()
    return default_data_dir().expanduser().resolve()


def state_dir() -> Path:
    """Каталог для PID/лога фонового процесса ($XDG_STATE_HOME/html-kb)."""
    env = os.environ.get("KB_STATE_DIR")
    if env:
        return Path(env).expanduser().resolve()
    base = os.environ.get("XDG_STATE_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".local" / "state"
    return root / "html-kb"


def _spawn_background(data_dir: Path, args) -> int:
    """Запускает `serve` в фоне (отвязанным от терминала) и возвращает управление."""
    state = state_dir()
    state.mkdir(parents=True, exist_ok=True)
    log_path = state / "serve.log"
    pid_path = state / "serve.pid"

    sys.stdout.flush()
    sys.stderr.flush()
    r_fd, w_fd = os.pipe()
    try:
        pid = os.fork()
    except OSError as exc:
        os.close(r_fd)
        os.close(w_fd)
        print(i18n.tr(f"Не удалось запустить в фоне: {exc}"), file=sys.stderr)
        return 1

    if pid > 0:
        os.close(w_fd)
        payload = b""
        try:
            ready, _, _ = select.select([r_fd], [], [], 30.0)
            if ready:
                payload = os.read(r_fd, 8192)
        finally:
            os.close(r_fd)
        text = payload.decode("utf-8", "replace").strip()
        if text.startswith("OK "):
            url = text[3:].strip()
            print(i18n.tr(f"Запущено в фоне: {url}"))
            print(i18n.tr(f"PID: {pid}"))
            print(i18n.tr(f"Лог: {log_path}"))
            print(i18n.tr(f"PID-файл: {pid_path}"))
            print(i18n.tr(f"Остановить: kill {pid}"))
            return 0
        err = text[4:].strip() if text.startswith("ERR ") else text
        if not err and log_path.is_file():
            try:
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                err = lines[-1] if lines else ""
            except OSError:
                err = ""
        # Дочерний процесс при ошибке сам завершается; ждём его, но не дольше 3 с.
        import time as _time

        deadline = _time.monotonic() + 3.0
        reaped = False
        while _time.monotonic() < deadline:
            try:
                waited_pid, _ = os.waitpid(pid, os.WNOHANG)
                if waited_pid == pid:
                    reaped = True
                    break
            except OSError:
                reaped = True
                break
            _time.sleep(0.05)
        if not reaped:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
            try:
                os.waitpid(pid, 0)
            except OSError:
                pass
        print(
            i18n.tr(f"Не удалось запустить в фоне: {err or 'см. ' + str(log_path)}"),
            file=sys.stderr,
        )
        return 1

    # --- дочерний процесс: отвязываемся от терминала и пишем в лог ---
    os.close(r_fd)
    sent = False

    def send_ready(ok: bool, message: str = "") -> None:
        nonlocal sent
        if sent:
            return
        sent = True
        prefix = "OK " if ok else "ERR "
        try:
            os.write(w_fd, (prefix + str(message or "")).encode("utf-8", "replace")[:8192])
        except OSError:
            pass
        try:
            os.close(w_fd)
        except OSError:
            pass

    try:
        os.setsid()
        signal.signal(signal.SIGHUP, signal.SIG_IGN)

        def _background_terminate(_signum, _frame):
            raise KeyboardInterrupt

        # Чтобы kill PID корректно останавливал сервер и убирал PID-файл.
        signal.signal(signal.SIGTERM, _background_terminate)
        try:
            os.chdir("/")
        except OSError:
            pass
        devnull = os.open(os.devnull, os.O_RDONLY)
        os.dup2(devnull, 0)
        if devnull > 2:
            os.close(devnull)
        log_fd = os.open(str(log_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        os.dup2(log_fd, 1)
        os.dup2(log_fd, 2)
        if log_fd > 2:
            os.close(log_fd)
    except Exception as exc:  # noqa: BLE001
        send_ready(False, str(exc))
        os._exit(1)

    code = 1
    try:
        pid_path.write_text(f"{os.getpid()}\n", encoding="utf-8")
        print(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} ===", flush=True)
        child_args = argparse.Namespace(**vars(args))
        child_args.bg = False
        code = cmd_serve(child_args, data_dir, ready_callback=send_ready)
    except Exception as exc:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        send_ready(False, str(exc))
        code = 1
    finally:
        send_ready(False, f"см. {log_path}")
        try:
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
        except Exception:
            pass
        try:
            if pid_path.is_file() and pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_path.unlink()
        except OSError:
            pass
    os._exit(code)


def open_database(data_dir: Path) -> sqlite3.Connection:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "articles").mkdir(parents=True, exist_ok=True)
    (data_dir / "files").mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "kb.sqlite3"
    conn = store.connect(db_path)
    store.init_db(conn)
    return conn


def cmd_serve(args, data_dir: Path, ready_callback=None) -> int:
    if getattr(args, "bg", False):
        return _spawn_background(data_dir, args)

    notified = False

    def ready(ok: bool, message: str = "") -> None:
        nonlocal notified
        if notified or ready_callback is None:
            return
        notified = True
        ready_callback(ok, message)

    try:
        conn = open_database(data_dir)
        conn.close()
    except Exception as exc:  # noqa: BLE001
        msg = i18n.tr(f"Не удалось открыть базу: {exc}")
        ready(False, msg)
        print(msg, file=sys.stderr)
        return 1

    settings = desktop.load_settings()
    if args.port is not None:
        port = args.port
    else:
        port = settings["port"]
    if not 1 <= port <= 65535:
        msg = i18n.tr("Порт должен быть целым числом от 1 до 65535.")
        ready(False, msg)
        print(msg, file=sys.stderr)
        return 2

    if args.host is not None:
        host = args.host
    else:
        host = "0.0.0.0" if settings["lan"] else "127.0.0.1"

    controller = desktop.ServerController(
        data_dir, data_dir / "kb.sqlite3", host, port
    )
    try:
        controller.start()
    except OSError as exc:
        reason = exc.strerror or str(exc)
        msg = i18n.tr(f"Не удалось запустить сервер на {host}:{port}: {reason}")
        ready(False, msg)
        print(msg, file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        ready(False, msg)
        print(msg, file=sys.stderr)
        return 1

    ready(True, controller.primary_url())

    try:
        print(i18n.tr(f"База знаний запущена: {controller.primary_url()}"), flush=True)
        for label, url in controller.address_items()[1:]:
            print(f"  {i18n.tr(label)}: {url}", flush=True)
        print(i18n.tr(f"Данные: {data_dir}"), flush=True)
        print(i18n.tr(f"Настройки: {desktop.config_path()}"), flush=True)

        use_tray = not args.no_tray
        if use_tray:
            ok, reason = desktop.tray_preconditions()
            if ok:
                print(i18n.tr("Трей: иконка «К» в системном трее"), flush=True)
                print(i18n.tr("Остановить: «Выход» в меню трея или Ctrl+C"), flush=True)
                try:
                    desktop.run_tray(controller)
                    return 0
                except desktop.TrayUnavailable as exc:
                    reason = str(exc)
                    use_tray = False
            else:
                use_tray = False
            if not use_tray:
                print(
                    i18n.tr(f"Трей недоступен ({reason}); сервер работает без иконки."),
                    flush=True,
                )
        if not use_tray:
            print(i18n.tr("Остановить: Ctrl+C"), flush=True)
            try:
                controller.wait()
            except KeyboardInterrupt:
                print("\n" + i18n.tr("Остановлено."))
        return 0
    finally:
        controller.stop()


def cmd_import(args, data_dir: Path) -> int:
    conn = open_database(data_dir)
    imported = duplicates = errors = 0
    try:
        files = list(iter_import_files(args.paths, data_dir))
        if not files:
            print("Поддерживаемые файлы (.html, .htm, .pdf, .jpg, .jpeg, .png) не найдены.")
            return 1
        for path in files:
            try:
                result = import_path(conn, data_dir, path)
            except Exception as exc:  # noqa: BLE001
                errors += 1
                print(f"! {path}: {exc}")
                continue
            title = result.get("title") or path.name
            if len(title) > 90:
                title = title[:89].rstrip() + "…"
            if result["status"] == "duplicate":
                duplicates += 1
                print(f"= [{result['id']}] {title} — уже в базе • {path.name}")
            else:
                imported += 1
                print(f"+ [{result['id']}] {title} • {path.name}")
    finally:
        conn.close()
    print(
        f"\nГотово. Импортировано: {imported}, дубликатов: {duplicates}, ошибок: {errors}."
    )
    print(f"База: {data_dir / 'kb.sqlite3'}")
    return 0 if errors == 0 else 1


def cmd_list(args, data_dir: Path) -> int:
    conn = open_database(data_dir)
    try:
        rows = store.list_articles(conn)
        if not rows:
            print("В базе пока нет статей.")
            return 0
        for row in rows:
            category = row["category_name"] or "Без раздела"
            date = str(row["saved_at"] or "")[:10]
            print(
                f"{row['id']:>4}  {category:<22.22}  {date}  "
                f"{row['site'] or 'файл':<28.28}  {row['title']}"
            )
    finally:
        conn.close()
    return 0


def cmd_stats(args, data_dir: Path) -> int:
    conn = open_database(data_dir)
    try:
        st = store.stats(conn)
        print(f"База: {data_dir / 'kb.sqlite3'}")
        print(
            f"Статей: {st['articles']} (из них PDF: {st['pdfs']}, "
            f"изображений: {st['images']}, заметок: {st.get('notes', 0)})"
        )
        print(f"Разделов: {st['categories']}")
        print(f"Ссылок и материалов: {st['links']}")
        print(f"Загруженных файлов: {st['files']}")
        print(f"Объём исходных файлов: {st['bytes']} байт")
    finally:
        conn.close()
    return 0


def cmd_reindex(args, data_dir: Path) -> int:
    conn = open_database(data_dir)
    try:
        count = reindex_all(conn)
        print(f"Поисковый индекс перестроен. Проиндексировано статей: {count}.")
    finally:
        conn.close()
    return 0


def cmd_export(args, data_dir: Path) -> int:
    conn = open_database(data_dir)
    try:
        if args.output:
            output = Path(args.output).expanduser()
        else:
            output = Path.cwd() / f"kb-archive-{datetime.now():%Y%m%d-%H%M%S}.zip"
        result = archive.export_archive(conn, data_dir, output)
    finally:
        conn.close()
    counts = result["counts"]
    print(f"Архив создан: {result['path']}")
    print(f"Размер: {result['size']} байт")
    print(
        "Содержимое: материалов {articles}, разделов {categories}, "
        "вложений {attachments}, ссылок {links}.".format(**counts)
    )
    return 0


def cmd_import_zip(args, data_dir: Path) -> int:
    zip_path = Path(args.archive).expanduser()
    if not zip_path.is_file():
        print(f"Архив не найден: {zip_path}")
        return 1
    if not args.yes:
        answer = input(
            "Текущая база будет полностью заменена содержимым архива. Продолжить? [y/N]: "
        ).strip().lower()
        if answer not in ("y", "yes", "д", "да"):
            print("Импорт отменён.")
            return 1
    result = archive.import_archive(data_dir, zip_path)
    print(
        "База импортирована: материалов {articles}, разделов {categories}, "
        "вложений {attachments}, ссылок {links}.".format(**result)
    )
    print(f"Данные: {data_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kb",
        description="Локальная база знаний для HTML-страниц, PDF и изображений.",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=None,
        help="Папка с базой (по умолчанию: ./data, в AppImage ~/.local/share/html-kb, настройка из settings.json или $KB_DATA)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Запустить веб-интерфейс")
    p_serve.add_argument(
        "--host",
        default=None,
        help="Адрес привязки (по умолчанию из настроек: 127.0.0.1 или 0.0.0.0)",
    )
    p_serve.add_argument(
        "--port",
        type=int,
        default=None,
        help="Порт (по умолчанию из настроек или 8765)",
    )
    p_serve.add_argument(
        "--no-tray",
        action="store_true",
        help="Не показывать иконку в системном трее",
    )
    p_serve.add_argument(
        "--bg",
        action="store_true",
        help="Запустить сервер в фоне (отвязать от терминала; PID и лог в ~/.local/state/html-kb)",
    )
    p_serve.set_defaults(func=cmd_serve)

    p_import = sub.add_parser("import", help="Импортировать HTML, PDF и изображения JPG/PNG")
    p_import.add_argument("paths", nargs="+", help="Файлы или папки (.html, .htm, .pdf, .jpg, .jpeg, .png)")
    p_import.set_defaults(func=cmd_import)

    p_list = sub.add_parser("list", help="Показать список статей")
    p_list.set_defaults(func=cmd_list)

    p_stats = sub.add_parser("stats", help="Показать статистику базы")
    p_stats.set_defaults(func=cmd_stats)

    p_reindex = sub.add_parser("reindex", help="Перестроить полнотекстовый индекс")
    p_reindex.set_defaults(func=cmd_reindex)

    p_export = sub.add_parser("export", help="Экспортировать базу в ZIP-архив")
    p_export.add_argument("output", nargs="?", help="Путь к ZIP-файлу (по умолчанию в текущей папке)")
    p_export.set_defaults(func=cmd_export)

    p_import_zip = sub.add_parser(
        "import-zip", help="Импортировать базу из ZIP-архива (полностью заменяет текущую)"
    )
    p_import_zip.add_argument("archive", help="Путь к ZIP-архиву")
    p_import_zip.add_argument("--yes", action="store_true", help="Не спрашивать подтверждение")
    p_import_zip.set_defaults(func=cmd_import_zip)

    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    # Удобный короткий запуск AppImage/CLI: `./kb --bg` или `./AppImage --bg`
    # без явной подкоманды равносилен `serve --bg`.
    if raw_args and not any(
        tok in {"serve", "import", "list", "stats", "reindex", "export", "import-zip", "-h", "--help"}
        for tok in raw_args
    ):
        if any(
            tok == "--bg"
            or tok.startswith("--port")
            or tok.startswith("--host")
            or tok == "--no-tray"
            for tok in raw_args
        ):
            global_opts: list[str] = []
            serve_opts: list[str] = []
            idx = 0
            while idx < len(raw_args):
                tok = raw_args[idx]
                if tok == "--data" and idx + 1 < len(raw_args):
                    global_opts.extend([tok, raw_args[idx + 1]])
                    idx += 2
                    continue
                if tok.startswith("--data="):
                    global_opts.append(tok)
                    idx += 1
                    continue
                serve_opts.append(tok)
                idx += 1
            raw_args = [*global_opts, "serve", *serve_opts]
    parser = build_parser()
    args = parser.parse_args(raw_args)
    data_dir = resolve_data_dir(args.data)
    return int(args.func(args, data_dir))


if __name__ == "__main__":
    raise SystemExit(main())
