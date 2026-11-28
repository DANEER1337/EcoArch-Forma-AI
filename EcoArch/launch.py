import argparse
import base64
import errno
import getpass
import os
import secrets
import socket
import subprocess
import warnings
from dataclasses import replace
from pathlib import Path

import uvicorn


def clipboard_text():
    command = (
        "$ErrorActionPreference='Stop'; "
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
        "Get-Clipboard -Raw -Format Text"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            encoding="utf-8",
            timeout=6,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise ValueError("Не удалось прочитать буфер обмена. Скопируйте ключ и повторите.") from None
    if not result.stdout.strip():
        raise ValueError("Буфер обмена пуст. Скопируйте ключ и повторите.")
    return result.stdout


def clean_key(text):
    key = text.strip().removeprefix("\x1b[200~").removesuffix("\x1b[201~").strip()
    if len(key) >= 2 and key[0] in {"'", '"'} and key[-1] == key[0]:
        key = key[1:-1].strip()
    if key[:7].casefold() == "bearer ":
        key = key[7:].strip()
    return key


def window_key(hint):
    try:
        script = Path(__file__).with_name("key-dialog.ps1").read_text(encoding="utf-8")
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-EncodedCommand", encoded],
            capture_output=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW,
            env={
                **{name: value for name, value in os.environ.items()
                   if not name.upper().endswith("_API_KEY")},
                "ECOARCH_KEY_HINT": hint,
            },
        )
    except (OSError, UnicodeError):
        raise RuntimeError("Не удалось открыть окно ввода ключа.") from None
    if result.returncode == 2:
        return ""
    if result.returncode == 3:
        raise KeyboardInterrupt
    if result.returncode != 0:
        raise RuntimeError("Не удалось открыть окно ввода ключа.")
    return result.stdout


def read_key(use_window=False, config=None):
    from providers import configure_runtime, get_config, validate_api_key

    config = config or get_config()
    if config.key and not use_window:
        configure_runtime(config)
        return config
    config = replace(config, key="")
    prompt = "Ключ OpenRouter"
    if os.name == "nt":
        prompt += " (V — взять скопированный ключ, Enter — без ИИ): "
    else:
        prompt += " (Enter — без ИИ): "
    hint = ""
    while True:
        if use_window:
            key = clean_key(window_key(hint))
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                key = clean_key(getpass.getpass(prompt))
        if not key:
            configure_runtime(config)
            print("EcoArch запускается без ИИ.", flush=True)
            return config
        try:
            if not use_window and os.name == "nt" and key.casefold() in {"v", "в"}:
                key = clean_key(clipboard_text())
            candidate = replace(config, key=key)
            validate_api_key(candidate)
        except ValueError as error:
            hint = str(error)
            print(error, flush=True)
            continue
        configure_runtime(candidate)
        print("Ключ принят. Разбор фото доступен на компьютере и телефоне.", flush=True)
        return candidate


def select_model(args):
    """Choose one Qwen model for photo analysis and follow-up questions."""
    from providers import DEFAULT_MODEL, QWEN_MODELS, get_config, make_config

    aliases = {"qwen-3.8": DEFAULT_MODEL, "qwen-3.5": "qwen/qwen3.5-flash-02-23"}
    if args.model is not None:
        selected = args.model.strip()
        model = aliases.get(selected, selected)
        if model not in QWEN_MODELS:
            raise ValueError("Для --model выберите qwen-3.8 или qwen-3.5.")
    else:
        print("Модель OpenRouter для фото и текста:", flush=True)
        print("1. Qwen3.8 Flash [по умолчанию]", flush=True)
        print("2. Qwen3.5 Flash", flush=True)
        print("0. Запустить без ИИ", flush=True)
        choices = {"1": DEFAULT_MODEL, "2": "qwen/qwen3.5-flash-02-23"}
        while True:
            choice = input("Выберите модель [1]: ").strip() or "1"
            if choice == "0":
                return make_config(), True
            if choice in choices:
                model = choices[choice]
                break
            print("Введите 1, 2 или 0.", flush=True)
    config = make_config(
        key="" if args.key_window or getattr(args, "public", False) else get_config().key,
        photo_model=model, text_model=model,
    )
    print(f"Выбрана модель: {QWEN_MODELS[model]}.", flush=True)
    return config, False


def serve_public(listener):
    from main import app
    from public_access import PublicAccess
    from public_tunnel import quick_tunnel

    port = listener.getsockname()[1]
    demo_path = Path(__file__).resolve().parent / "data" / "public-demo.sqlite3"
    local_path = os.environ.get("ECOARCH_DB_PATH")
    if local_path and Path(local_path).resolve() == demo_path.resolve():
        raise RuntimeError("Для обычного и публичного журнала нужны разные файлы.")

    print("Открываю временную ссылку Cloudflare…", flush=True)
    with quick_tunnel(port) as hostname:
        settings = {"ECOARCH_ALLOWED_HOSTS": hostname, "ECOARCH_DB_PATH": str(demo_path)}
        previous = {name: os.environ.get(name) for name in settings}
        password = secrets.token_urlsafe(15)
        os.environ.update(settings)
        try:
            gate = PublicAccess(app, hostname, password)
            config = uvicorn.Config(gate, host="127.0.0.1", port=port, proxy_headers=False,
                                    access_log=False)
            print(f"Ссылка для гостей: https://{hostname}/\nЛогин: ecoarch\nПароль: {password}",
                  flush=True)
            print("У гостей общий демонстрационный журнал. Ctrl+C закроет ссылку.", flush=True)
            uvicorn.Server(config).run(sockets=[listener])
        finally:
            for name, value in previous.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, exit_on_error=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--lan", dest="lan", action="store_true", help="Доступ из домашней сети")
    mode.add_argument("--local", dest="lan", action="store_false", help="Доступ только с компьютера")
    mode.add_argument("--public", action="store_true", help="Временная HTTPS-ссылка для гостей")
    parser.set_defaults(lan=True)
    parser.add_argument("--port", type=int)
    parser.add_argument("--key-window", action="store_true", help="Открыть окно ввода ключа в Windows")
    parser.add_argument("--model", help="qwen-3.8 или qwen-3.5, одна модель для фото и текста")
    try:
        args, unknown = parser.parse_known_args()
    except argparse.ArgumentError:
        parser.error("Проверьте параметры запуска. Ключ вводится только в скрытом поле после запуска.")
    if unknown:
        parser.error("Неизвестный параметр. Ключ вводится только в скрытом поле после запуска.")
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("Порт должен быть от 1 до 65535.")
    if args.port is None:
        args.port = 0 if args.public else 8000
    if args.key_window and os.name != "nt":
        parser.error("Окно ввода ключа доступно в Windows.")
    host = "0.0.0.0" if args.lan and not args.public else "127.0.0.1"

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((host, args.port))
            listener.listen()
        except OSError as error:
            if error.errno == errno.EADDRINUSE or getattr(error, "winerror", None) in {10013, 10048}:
                print(f"Порт {args.port} занят или недоступен. Остановите предыдущий EcoArch через Ctrl+C.")
            else:
                print(f"Не удалось открыть порт {args.port}. Выберите другой через --port.")
            return 1
        from providers import configure_runtime, make_config

        selected = None
        try:
            try:
                selected, skip_key = select_model(args)
                if skip_key:
                    selected = replace(selected, key="")
                    configure_runtime(selected)
                    print("EcoArch запускается без ИИ.", flush=True)
                else:
                    selected = read_key(args.key_window, selected)
            except (EOFError, getpass.GetPassWarning):
                print("Для скрытого ввода используйте интерактивный терминал или параметр --key-window в Windows.")
                return 1
            except KeyboardInterrupt:
                return 130
            except (RuntimeError, ValueError) as error:
                print(error, flush=True)
                return 1

            if args.public:
                try:
                    serve_public(listener)
                except KeyboardInterrupt:
                    return 130
                except (OSError, RuntimeError) as error:
                    print(error, flush=True)
                    return 1
                return 0

            print(f"Компьютер: http://127.0.0.1:{args.port}/", flush=True)
            if args.lan:
                print(f"Телефон в той же сети: http://IP-компьютера:{args.port}/", flush=True)
            print("Оставьте терминал открытым. Ctrl+C останавливает сервер.", flush=True)
            config = uvicorn.Config("main:app", host=host, port=args.port, proxy_headers=False)
            uvicorn.Server(config).run(sockets=[listener])
        finally:
            configure_runtime(replace(selected, key="") if selected else make_config())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
