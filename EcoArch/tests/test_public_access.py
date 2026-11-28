"""Exercise the real EcoArch routes through the public tunnel's ASGI gate."""

import os
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx
from starlette.responses import Response

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import main
from public_access import PublicAccess


class PublicAccessTests(unittest.IsolatedAsyncioTestCase):
    hostname = "ecoarch-fixture.trycloudflare.com"

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(prefix="ecoarch-public-test-")
        self.addCleanup(directory.cleanup)
        environment = patch.dict(os.environ, {
            "ECOARCH_DB_PATH": str(Path(directory.name) / "guest.sqlite3"),
            "ECOARCH_ALLOWED_HOSTS": self.hostname,
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.origin = "https://" + self.hostname
        self.auth = ("ecoarch", secrets.token_urlsafe(24))
        self.gate = PublicAccess(main.app, self.hostname, self.auth[1])
        self.client = self.tunnel_client("127.0.0.1")

    def tunnel_client(self, peer):
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.gate, client=(peer, 51000)),
            base_url="http://" + self.hostname,
            headers={"X-Forwarded-Proto": "https"},
        )
        self.addAsyncCleanup(client.aclose)
        return client

    def assert_no_store(self, response):
        directives = response.headers["Cache-Control"].lower().split(",")
        self.assertIn("no-store", [item.strip() for item in directives])

    async def test_anonymous_and_wrong_password_requests_are_challenged_on_every_route(self):
        for path in ("/", "/app.js", "/api/status", "/api/surveys/backup"):
            for auth in (None, ("ecoarch", "wrong-password")):
                with self.subTest(path=path, auth=auth):
                    response = await self.client.get(path, auth=auth)
                    self.assertEqual(response.status_code, 401)
                    self.assertTrue(response.headers["WWW-Authenticate"].lower().startswith("basic "))
                    self.assert_no_store(response)

    async def test_public_site_and_assets_load_with_password_and_cannot_be_cached(self):
        for path in ("/", "/app.js", "/style.css", "/api/status"):
            with self.subTest(path=path):
                response = await self.client.get(path, auth=self.auth)
                self.assertEqual(response.status_code, 200)
                self.assert_no_store(response)

    async def test_authenticated_browser_can_save_and_reopen_only_from_its_own_origin(self):
        card = {"id": "guest-test", "draft": True, "title": "Осмотр двора"}
        for origin in ("https://other.example", "http://" + self.hostname):
            with self.subTest(origin=origin):
                denied = await self.client.post("/api/surveys/import", auth=self.auth,
                                                json=card, headers={"Origin": origin})
                self.assertEqual(denied.status_code, 403)
                self.assert_no_store(denied)
        journal = await self.client.get("/api/surveys", auth=self.auth)
        self.assertEqual(journal.json()["records"], [])
        saved = await self.client.post("/api/surveys/import", auth=self.auth, json=card,
                                       headers={"Origin": self.origin, "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.json()["imported"])
        self.assert_no_store(saved)
        opened = await self.client.get("/api/surveys/guest-test", auth=self.auth)
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(opened.json()["title"], card["title"])

    async def test_public_hostname_and_secure_scheme_are_bound_to_this_tunnel(self):
        for headers in ({"Host": "other.trycloudflare.com"}, {"Host": "127.0.0.1"},
                        {"Host": self.hostname + ":8080"}, {"X-Forwarded-Proto": "http"}):
            with self.subTest(headers=headers):
                response = await self.client.get("/api/status", headers=headers, auth=self.auth)
                self.assertNotEqual(response.status_code, 200)
                self.assert_no_store(response)
        explicit_port = await self.client.get(
            "/api/status", headers={"Host": self.hostname + ":443"}, auth=self.auth,
        )
        self.assertEqual(explicit_port.status_code, 200)

    async def test_forwarded_https_is_accepted_only_from_the_loopback_connector(self):
        remote = self.tunnel_client("192.0.2.1")
        response = await remote.get("/api/status", auth=self.auth)
        self.assertGreaterEqual(response.status_code, 400)
        self.assert_no_store(response)

    async def test_tunnel_credentials_and_proxy_headers_stay_out_of_inner_app(self):
        observed = {}

        async def inner(scope, receive, send):
            observed["headers"] = {name for name, _ in scope["headers"]}
            observed["scheme"] = scope["scheme"]
            await Response("ok")(scope, receive, send)

        gate = PublicAccess(inner, self.hostname, self.auth[1])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=gate), base_url="http://" + self.hostname,
        ) as client:
            response = await client.get("/", auth=self.auth, headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-For": "192.0.2.1",
                "Origin": self.origin,
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(observed["scheme"], "https")
        self.assertIn(b"origin", observed["headers"])
        private_headers = {b"authorization", b"x-forwarded-for", b"x-forwarded-proto"}
        self.assertTrue(private_headers.isdisjoint(observed["headers"]))


if __name__ == "__main__":
    unittest.main()
