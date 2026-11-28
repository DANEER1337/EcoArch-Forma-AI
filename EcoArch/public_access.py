"""Access gate for the separate loopback server connected to a public tunnel."""

import base64
import hmac
import ipaddress

from starlette.responses import PlainTextResponse


class PublicAccess:
    def __init__(self, app, hostname: str, password: str):
        if not hostname or not password:
            raise ValueError("Для публичного доступа нужны адрес сайта и пароль.")
        self.app = app
        host = hostname.lower().encode("ascii")
        self.authorities = {host, host + b":443"}
        self.credentials = base64.b64encode(("ecoarch:" + password).encode("utf-8"))

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        if scope["type"] != "http":
            return

        headers = [(name.lower(), value) for name, value in scope["headers"]]
        hosts = [value.lower() for name, value in headers if name == b"host"]
        protocols = [value.lower() for name, value in headers if name == b"x-forwarded-proto"]
        peer = scope.get("client")
        try:
            loopback = bool(peer) and ipaddress.ip_address(peer[0]).is_loopback
        except ValueError:
            loopback = False

        async def no_cache(message):
            if message["type"] == "http.response.start":
                outgoing = [(name, value) for name, value in message.get("headers", [])
                            if name.lower() != b"cache-control"]
                outgoing.append((b"cache-control", b"no-store"))
                message = {**message, "headers": outgoing}
            await send(message)

        if len(hosts) != 1 or hosts[0] not in self.authorities:
            response = PlainTextResponse("Откройте адрес, указанный при запуске EcoArch.", status_code=400)
            return await response(scope, receive, no_cache)
        if not loopback or protocols != [b"https"]:
            response = PlainTextResponse("Откройте защищённую HTTPS-ссылку EcoArch.", status_code=403)
            return await response(scope, receive, no_cache)

        auth = [value for name, value in headers if name == b"authorization"]
        scheme, _, credential = (auth[0] if len(auth) == 1 else b"").partition(b" ")
        if scheme.lower() != b"basic" or not hmac.compare_digest(self.credentials, credential):
            response = PlainTextResponse(
                "Введите логин и пароль, которые вам передал организатор.",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="EcoArch", charset="UTF-8"'},
            )
            return await response(scope, receive, no_cache)

        # Forward the original Host and Origin for the application's same-origin
        # checks. Only this loopback adapter interprets proxy identity and TLS.
        public_headers = [
            (name, value) for name, value in headers
            if name not in {b"authorization", b"proxy-authorization", b"forwarded", b"x-real-ip",
                            b"true-client-ip", b"cdn-loop"}
            and not name.startswith((b"x-forwarded-", b"cf-"))
        ]
        return await self.app({**scope, "scheme": "https", "headers": public_headers}, receive, no_cache)
