"""Request boundaries for the shared local-network prototype.

These checks stop browser-origin attacks and bound simultaneous expensive work.
They are not user authentication: people with access to the trusted LAN share
the journal and server-side AI connection.
"""

import ipaddress
import os
import socket
import threading
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse


_LOCAL_NAMES = {"localhost", socket.gethostname().casefold().rstrip(".")}
_LOCAL_NAMES.add(socket.getfqdn().casefold().rstrip("."))
_LOCAL_NAMES.add(socket.gethostname().casefold().rstrip(".") + ".local")
_LOCAL_NETWORKS = tuple(ipaddress.ip_network(value) for value in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    "169.254.0.0/16", "::1/128", "fc00::/7", "fe80::/10",
))
WORK_LIMITS = {"ai": 2, "image": 2, "report": 2, "journal": 2}
WORK_ROUTES = {
    "/api/analyze": "ai", "/api/followup": "ai",
    "/api/convert-heic": "image", "/api/report": "report",
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "font-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _authority(value: str) -> tuple[str, int | None]:
    if not value or any(ord(character) <= 32 or ord(character) >= 127 for character in value):
        raise ValueError("Invalid authority")
    parsed = urlsplit("//" + value)
    if (
        not parsed.hostname or parsed.username is not None or parsed.password is not None
        or parsed.path or parsed.query or parsed.fragment
    ):
        raise ValueError("Invalid authority")
    port = parsed.port
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    hostname = parsed.hostname.casefold().rstrip(".")
    try:
        hostname = str(ipaddress.ip_address(hostname)).casefold()
    except ValueError:
        pass
    return hostname, port


def _allowed_host(hostname: str) -> bool:
    if hostname in _LOCAL_NAMES:
        return True
    try:
        address = ipaddress.ip_address(hostname)
        if any(address.version == network.version and address in network for network in _LOCAL_NETWORKS):
            return True
    except ValueError:
        pass
    # Domains for a deliberate deployment are opt-in. Do not trust arbitrary
    # domains that happen to resolve to this machine (DNS rebinding).
    for configured in os.getenv("ECOARCH_ALLOWED_HOSTS", "").split(","):
        configured = configured.strip()
        if not configured:
            continue
        try:
            allowed, port = _authority(configured)
        except ValueError:
            continue
        if port is None and "*" not in allowed and hostname == allowed:
            return True
    return False


def _request_origin(request: Request) -> tuple[str, str, int]:
    hosts = request.headers.getlist("host")
    try:
        if len(hosts) != 1:
            raise ValueError("Expected one Host")
        host, port = _authority(hosts[0])
        scheme = request.scope.get("scheme", "http")
        if scheme not in {"http", "https"} or not _allowed_host(host):
            raise ValueError("Untrusted host")
    except ValueError:
        raise HTTPException(400, "Откройте EcoArch по адресу компьютера или разрешённому адресу сайта.") from None
    return scheme, host, port or (443 if scheme == "https" else 80)


def require_same_origin(request: Request) -> None:
    expected = _request_origin(request)
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None and fetch_site.casefold() not in {"same-origin", "none"}:
        raise HTTPException(403, "Откройте сайт EcoArch напрямую и повторите действие.")
    origins = request.headers.getlist("origin")
    if not origins:
        return
    try:
        if len(origins) != 1:
            raise ValueError("Expected one Origin")
        origin = urlsplit(origins[0])
        if origin.scheme not in {"http", "https"} or origin.path or origin.query or origin.fragment:
            raise ValueError("Invalid Origin")
        host, port = _authority(origin.netloc)
        actual = (origin.scheme, host, port or (443 if origin.scheme == "https" else 80))
        if actual != expected:
            raise ValueError("Different origin")
    except ValueError:
        raise HTTPException(403, "Откройте сайт EcoArch напрямую и повторите действие.") from None


class WorkSlots:
    """Fail fast instead of accumulating requests or starting unlimited work."""

    def __init__(self, limits=None):
        self.limits = dict(WORK_LIMITS if limits is None else limits)
        self._active = {kind: 0 for kind in self.limits}
        self._lock = threading.Lock()

    def acquire(self, kind: str) -> bool:
        with self._lock:
            if self._active[kind] >= self.limits[kind]:
                return False
            self._active[kind] += 1
            return True

    def release(self, kind: str) -> None:
        with self._lock:
            self._active[kind] -= 1


class RequestSecurityMiddleware:
    def __init__(self, app):
        self.app = app
        self.slots = WorkSlots()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        is_api = path == "/api" or path.startswith("/api/")

        async def secure_send(message):
            if message["type"] == "http.response.start":
                headers = dict(SECURITY_HEADERS)
                if is_api:
                    headers["Cache-Control"] = "no-store"
                elif path == "/":
                    headers["Cache-Control"] = "no-cache"
                replaced = {name.lower().encode("ascii") for name in headers}
                message = {
                    **message,
                    "headers": [(name, value) for name, value in message.get("headers", []) if name.lower() not in replaced]
                    + [(name.lower().encode("ascii"), value.encode("ascii")) for name, value in headers.items()],
                }
            await send(message)

        request = Request(scope)
        try:
            _request_origin(request)
            if is_api:
                require_same_origin(request)
            if scope["method"] == "POST" and path in {"/api/analyze", "/api/followup"}:
                content_type = request.headers.get("content-type", "").partition(";")[0].strip().casefold()
                if content_type != "application/json":
                    raise HTTPException(415, "Отправьте запрос в формате JSON.")
        except HTTPException as error:
            return await JSONResponse({"detail": error.detail}, status_code=error.status_code)(scope, receive, secure_send)

        kind = WORK_ROUTES.get(path) if scope["method"] == "POST" else None
        if (
            (scope["method"] == "PUT" and path.startswith("/api/surveys/"))
            or (scope["method"] == "POST" and path == "/api/surveys/import")
        ):
            kind = "journal"
        if kind and not self.slots.acquire(kind):
            return await JSONResponse(
                {"detail": "Сервер занят другими запросами. Подождите несколько секунд и повторите действие."},
                status_code=429, headers={"Retry-After": "3"},
            )(scope, receive, secure_send)
        try:
            await self.app(scope, receive, secure_send)
        finally:
            if kind:
                self.slots.release(kind)
