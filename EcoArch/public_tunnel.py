"""Open one temporary Cloudflare HTTPS tunnel to the local demo listener."""

import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path


_PUBLIC_URL = re.compile(
    rb"(?<![^\s|])https://([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com)/?(?=[\s|]|$)"
)
_START_TIMEOUT = 60
_CHILD_ENV = {
    "SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "TMPDIR",
    "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
    "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
}


def _watch_output(stream, ready, stopping):
    hostname = None
    connected = False
    announced = False
    try:
        while line := stream.readline(4096):
            if announced:
                continue
            match = _PUBLIC_URL.search(line)
            if match:
                hostname = match.group(1).decode("ascii")
            if b"Registered tunnel connection" in line:
                connected = True
            if hostname and connected:
                ready.put_nowait(hostname)
                announced = True
    finally:
        if not announced:
            ready.put_nowait(None)
        elif not stopping.is_set():
            print("Туннель Cloudflare закрылся. Для новой ссылки перезапустите публичный показ.", flush=True)


@contextmanager
def quick_tunnel(port):
    """Yield the assigned hostname after the first edge connection is established."""
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Укажите порт от 1 до 65535.")
    binary = shutil.which(os.environ.get("ECOARCH_CLOUDFLARED") or "cloudflared")
    if not binary:
        raise RuntimeError("Не найден cloudflared. Установите его или укажите путь в ECOARCH_CLOUDFLARED.")

    # An existing named tunnel may contain ingress rules for unrelated services.
    with tempfile.TemporaryDirectory(prefix="ecoarch-tunnel-") as directory:
        config = Path(directory) / "config.yml"
        config.write_text("{}\n", encoding="ascii")
        command = [
            binary, "tunnel", "--config", str(config), "--no-autoupdate",
            "--protocol", "http2", "--metrics", "127.0.0.1:0",
            "--url", f"http://127.0.0.1:{port}",
        ]
        try:
            process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env={key: value for key, value in os.environ.items() if key.upper() in _CHILD_ENV},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            raise RuntimeError("Не удалось запустить cloudflared. Проверьте установку программы.") from None

        ready = queue.Queue(maxsize=1)
        stopping = threading.Event()
        reader = threading.Thread(target=_watch_output, args=(process.stdout, ready, stopping), daemon=True)
        try:
            reader.start()
            try:
                hostname = ready.get(timeout=_START_TIMEOUT)
            except queue.Empty:
                raise RuntimeError("Cloudflare не подключился за минуту. Проверьте интернет и исходящий TCP-порт 7844.") from None
            if not hostname or process.poll() is not None:
                raise RuntimeError("Cloudflare не открыл туннель. Проверьте подключение к интернету и повторите запуск.")
            yield hostname
        finally:
            stopping.set()
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            if reader.ident is not None:
                reader.join(timeout=2)
            process.stdout.close()
