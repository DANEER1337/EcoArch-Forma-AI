"""Security boundaries with temporary records and local, mocked AI work."""

import asyncio
import base64
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import main
import providers
from security import RequestSecurityMiddleware, WorkSlots

PHOTO = base64.b64encode((PROJECT / "public" / "example-courtyard.jpg").read_bytes()).decode("ascii")
ANSWER = "Что видно\nНа дорожке видны трещины."


class RequestBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="ecoarch-security-")
        self.addCleanup(self.directory.cleanup)
        environment = patch.dict(os.environ, {
            "ECOARCH_DB_PATH": str(Path(self.directory.name) / "journal.sqlite3"),
            "ECOARCH_ALLOWED_HOSTS": "",
        })
        environment.start()
        self.addCleanup(environment.stop)
        providers.configure_runtime(providers.make_config(key=""))
        self.addCleanup(providers.configure_runtime, None)
        self.client = TestClient(main.app, base_url="http://localhost")
        self.addCleanup(self.client.close)

    def test_loopback_and_private_network_hosts_work_without_trusting_arbitrary_domains(self):
        for host in ("localhost", "LOCALHOST:8000", "127.0.0.1:8000", "192.168.1.12:8000", "10.2.3.4", "172.16.1.2", "[::1]:8000", "[fd00::12]:8000"):
            with self.subTest(host=host):
                response = self.client.get("/api/status", headers={"Host": host})
                self.assertEqual(response.status_code, 200)
        for host in ("attacker.example", "localhost.attacker.example", "8.8.8.8", "localhost@attacker.example", "localhost:99999", ""):
            with self.subTest(host=host):
                response = self.client.get("/api/status", headers={"Host": host})
                self.assertEqual(response.status_code, 400)
                self.assertNotIn("attacker.example", response.text)

    def test_matching_attacker_host_and_origin_cannot_read_write_or_invoke_ai(self):
        headers = {"Host": "attacker.example", "Origin": "http://attacker.example"}
        with patch.object(main, "request_completion") as completion:
            for method, path, body in (
                ("GET", "/api/surveys/backup", None),
                ("PUT", "/api/surveys/fixture", {"id": "fixture", "draft": True}),
                ("POST", "/api/analyze", {"photo": PHOTO}),
            ):
                with self.subTest(method=method):
                    response = self.client.request(method, path, headers=headers, json=body)
                    self.assertEqual(response.status_code, 400)
            completion.assert_not_called()
        self.assertEqual(self.client.get("/api/surveys").json()["records"], [])

    def test_only_explicit_deployment_domains_are_enabled_by_configuration(self):
        with patch.dict(os.environ, {"ECOARCH_ALLOWED_HOSTS": "demo.example, *.bad.example, https://invalid.example, demo.example:8000"}):
            self.assertEqual(self.client.get("/api/status", headers={"Host": "demo.example:8000"}).status_code, 200)
            for host in ("other.example", "x.bad.example", "invalid.example"):
                self.assertEqual(self.client.get("/api/status", headers={"Host": host}).status_code, 400)

    def test_origin_and_fetch_metadata_reject_foreign_pages_before_mutation(self):
        for headers in (
            {"Origin": "https://other.example"}, {"Origin": "null"},
            {"Origin": "http://localhost/"}, {"Origin": "http://localhost:8000"},
            {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
        ):
            with self.subTest(headers=headers):
                response = self.client.put("/api/surveys/test", headers=headers, json={"id": "test", "draft": True})
                self.assertEqual(response.status_code, 403)
        for headers in ({"Origin": "http://LOCALHOST:80"}, {"Sec-Fetch-Site": "same-origin"}, {"Sec-Fetch-Site": "none"}, {}):
            with self.subTest(headers=headers):
                self.assertEqual(self.client.get("/api/surveys", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/surveys").json()["records"], [])

    def test_sensitive_endpoints_reject_non_json_even_when_origin_is_absent(self):
        with patch.object(main, "request_completion") as completion:
            for route in ("/api/analyze", "/api/followup", "/api/report", "/api/surveys/import"):
                with self.subTest(route=route):
                    response = self.client.post(route, content=b"{}", headers={"Content-Type": "text/plain"})
                    self.assertEqual(response.status_code, 415)
            completion.assert_not_called()

    def test_browser_headers_and_no_store_cover_success_and_errors(self):
        self.client.put("/api/surveys/fixture", json={"id": "fixture", "draft": True})
        for route in ("/", "/app.js", "/api/status", "/api/surveys", "/api/surveys/fixture", "/api/surveys/backup", "/not-found"):
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
                self.assertEqual(response.headers["x-frame-options"], "DENY")
                self.assertEqual(response.headers["referrer-policy"], "no-referrer")
                self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
                self.assertIn("script-src 'self'", response.headers["content-security-policy"])
                self.assertIn("camera=(self)", response.headers["permissions-policy"])
                if route.startswith("/api/"):
                    self.assertEqual(response.headers["cache-control"], "no-store")
        rejected = self.client.get("/api/status", headers={"Host": "attacker.example"})
        self.assertEqual(rejected.headers["cache-control"], "no-store")
        self.assertEqual(rejected.headers["x-frame-options"], "DENY")

    def test_private_source_database_and_unused_documentation_are_not_served(self):
        for route in ("/providers.py", "/.env", "/data/ecoarch.sqlite3", "/../main.py", "/docs", "/redoc", "/openapi.json"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 404)


class WorkBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        providers.configure_runtime(providers.make_config(key="offline-security-fixture-key"))
        self.addCleanup(providers.configure_runtime, None)

    async def test_ai_photo_followup_share_two_slots_and_busy_work_never_calls_model(self):
        entered = 0
        ready, release = asyncio.Event(), asyncio.Event()

        async def blocked(key, payload, config):
            nonlocal entered
            entered += 1
            if entered == 2:
                ready.set()
            await release.wait()
            text = "SITE_PHOTO" if payload["max_tokens"] == 24 else ANSWER
            return {"text": text, "model": payload["model"]}

        with patch.object(main, "request_completion", side_effect=blocked):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://localhost") as client:
                work = [asyncio.create_task(client.post("/api/analyze", json={"photo": PHOTO})) for _ in range(2)]
                try:
                    await asyncio.wait_for(ready.wait(), timeout=5)
                    for route, body in (
                        ("/api/analyze", {"photo": PHOTO}),
                        ("/api/followup", {"analysis": {"text": ANSWER}, "question": "Что проверить?"}),
                    ):
                        busy = await client.post(route, json=body)
                        self.assertEqual(busy.status_code, 429)
                        self.assertEqual(busy.headers["retry-after"], "3")
                        self.assertEqual(busy.headers["cache-control"], "no-store")
                    self.assertEqual(entered, 2)
                finally:
                    release.set()
                    results = await asyncio.gather(*work)
                self.assertEqual([response.status_code for response in results], [200, 200])
                self.assertEqual((await client.post("/api/analyze", json={"photo": PHOTO})).status_code, 200)

    async def test_ai_slot_released_when_the_work_fails(self):
        with patch.object(main, "request_completion", side_effect=HTTPException(502, "Тестовый сбой")):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://localhost") as client:
                for _ in range(4):
                    response = await client.post("/api/analyze", json={"photo": PHOTO})
                    self.assertEqual(response.status_code, 502)

    async def test_cancelled_request_releases_slot(self):
        entered = asyncio.Event()
        release = asyncio.Event()
        app = FastAPI()
        app.add_middleware(RequestSecurityMiddleware)

        @app.post("/api/analyze")
        async def blocked():
            entered.set()
            await release.wait()
            return {"ok": True}

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            job = asyncio.create_task(client.post("/api/analyze", json={}))
            await asyncio.wait_for(entered.wait(), timeout=3)
            job.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await job
            # Hold two new requests. A leaked slot would reject one of them.
            jobs = [asyncio.create_task(client.post("/api/analyze", json={})) for _ in range(2)]
            await asyncio.sleep(.05)
            release.set()
            results = await asyncio.gather(*jobs)
            self.assertEqual([result.status_code for result in results], [200, 200])

    async def test_heic_and_pdf_have_independent_bounded_work_slots(self):
        for route in ("/api/convert-heic", "/api/report"):
            with self.subTest(route=route):
                entered = 0
                ready, release = asyncio.Event(), asyncio.Event()
                app = FastAPI()
                app.add_middleware(RequestSecurityMiddleware)

                async def blocked():
                    nonlocal entered
                    entered += 1
                    if entered == 2:
                        ready.set()
                    await release.wait()
                    return {"ok": True}

                app.add_api_route(route, blocked, methods=["POST"])
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
                    jobs = [asyncio.create_task(client.post(route, content=b"fixture")) for _ in range(2)]
                    try:
                        await asyncio.wait_for(ready.wait(), timeout=3)
                        self.assertEqual((await client.post(route, content=b"fixture")).status_code, 429)
                    finally:
                        release.set()
                        results = await asyncio.gather(*jobs)
                    self.assertEqual([response.status_code for response in results], [200, 200])

    async def test_busy_journal_write_does_not_mutate_and_later_retry_succeeds(self):
        entered = 0
        ready, release = asyncio.Event(), asyncio.Event()
        mutations = []
        app = FastAPI()
        app.add_middleware(RequestSecurityMiddleware)

        async def write(survey_id: str = "import"):
            nonlocal entered
            entered += 1
            if entered == 2:
                ready.set()
            await release.wait()
            mutations.append(survey_id)
            return {"saved": True}

        app.add_api_route("/api/surveys/{survey_id}", write, methods=["PUT"])
        app.add_api_route("/api/surveys/import", write, methods=["POST"])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            jobs = [
                asyncio.create_task(client.put("/api/surveys/first", json={})),
                asyncio.create_task(client.post("/api/surveys/import", json={})),
            ]
            try:
                await asyncio.wait_for(ready.wait(), timeout=3)
                busy = await client.put("/api/surveys/retry", json={})
                self.assertEqual(busy.status_code, 429)
                self.assertEqual(entered, 2)
                self.assertEqual(mutations, [])
            finally:
                release.set()
                results = await asyncio.gather(*jobs)
            self.assertEqual([response.status_code for response in results], [200, 200])
            self.assertEqual((await client.put("/api/surveys/retry", json={})).status_code, 200)
            self.assertCountEqual(mutations, ["first", "import", "retry"])


if __name__ == "__main__":
    unittest.main()
